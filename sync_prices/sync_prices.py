"""
Sync all product prices from ERPNext (selling price list) to OpenCart.

Run from the project root:
    python -m sync_prices.sync_prices              # apply changes
    python -m sync_prices.sync_prices --dry-run    # only show what would change
    python -m sync_prices.sync_prices --price-list "Standard Selling"

Flow:
    1. Fetch every Item Price of the selling price list from ERPNext (paginated).
    2. Fetch every product sku/price from OpenCart (one query through db_bridge.php).
    3. Compare and update only the products whose price changed (batched UPDATE ... CASE).
    4. Same for option values (product_option_value.ciopsku).
"""
import argparse
import asyncio
import json
import time

from colorama import Fore, init

from app.config.settings import env_settings
from app.services.ERPNext_services.item_service import Item, get_shared_client, close_shared_client
from app.utils.db_utils import sql_query
from app.utils.logger import get_logger

init(autoreset=True)
logger = get_logger(__name__)
db_prefix = env_settings.DB_PREFIX

DEFAULT_PRICE_LIST = "Standard Selling"
ERP_PAGE_SIZE = 1000
UPDATE_BATCH_SIZE = 200
TRIES = 5


def _sql_str(value: str) -> str:
    """escape a value for use inside a single-quoted SQL string"""
    return str(value).replace("\\", "\\\\").replace("'", "\\'")


async def _retry(func, *args, what: str):
    last_error = None
    for i in range(TRIES):
        try:
            return await func(*args)
        except Exception as e:
            last_error = e
            logger.warning(Fore.YELLOW + f"Try [ {i + 1}/{TRIES} ] failed while {what}: {e}")
            await asyncio.sleep(2 * (i + 1))
    raise RuntimeError(f"failed while {what} after {TRIES} tries: {last_error}")


# ── ERPNext ──────────────────────────────────────────────────────────────────
async def get_erp_selling_prices(price_list: str) -> dict[str, float]:
    """return {item_code: price} for every item in the selling price list"""
    item = Item()
    client = get_shared_client()
    filters = [["price_list", "=", price_list], ["selling", "=", 1]]
    prices: dict[str, float] = {}
    start = 0

    while True:
        params = {
            "filters": json.dumps(filters),
            "fields": json.dumps(["item_code", "price_list_rate", "valid_from", "modified"]),
            # newest first, so the first record we keep per item is the latest one
            "order_by": "valid_from desc, modified desc",
            "limit_start": start,
            "limit_page_length": ERP_PAGE_SIZE,
        }

        async def fetch_page():
            response = await client.get(f"{item.erp_url}/Item Price", headers=item.erp_headers, params=params)
            response.raise_for_status()
            return response.json().get("data", [])

        page = await _retry(fetch_page, what=f"fetching Item Price page (start={start})")
        for record in page:
            code = record.get("item_code")
            rate = record.get("price_list_rate")
            if not code or code in prices or rate in (None, 0):
                continue
            try:
                prices[code] = float(rate)
            except (TypeError, ValueError):
                continue

        logger.info(f"fetched {len(page)} price records from ERPNext (start={start})")
        if len(page) < ERP_PAGE_SIZE:
            break
        start += ERP_PAGE_SIZE

    return prices


# ── OpenCart ─────────────────────────────────────────────────────────────────
async def get_opencart_product_prices() -> dict[str, float]:
    query = f"SELECT sku, price FROM {db_prefix}product WHERE sku IS NOT NULL AND sku <> '';"
    result = await _retry(sql_query, query, what="fetching OpenCart products")
    return {row["sku"]: float(row["price"] or 0) for row in result["sql_data"].get("data", [])}


async def get_opencart_option_prices() -> dict[str, float]:
    query = f"""SELECT ciopsku, MAX(price) AS price FROM {db_prefix}product_option_value
                WHERE ciopsku IS NOT NULL AND ciopsku <> '' GROUP BY ciopsku;"""
    try:
        result = await _retry(sql_query, query, what="fetching OpenCart option values")
    except RuntimeError as e:
        logger.warning(Fore.YELLOW + f"skipping option prices: {e}")
        return {}
    return {row["ciopsku"]: float(row["price"] or 0) for row in result["sql_data"].get("data", [])}


async def bulk_update_prices(table: str, key_column: str, changes: dict[str, float]) -> tuple[int, list[str]]:
    """update price for many rows with one query per batch, returns (updated_count, failed_keys)"""
    updated, failed = 0, []
    keys = list(changes)
    for i in range(0, len(keys), UPDATE_BATCH_SIZE):
        batch = keys[i:i + UPDATE_BATCH_SIZE]
        cases = " ".join(f"WHEN '{_sql_str(k)}' THEN {changes[k]:.4f}" for k in batch)
        in_list = ", ".join(f"'{_sql_str(k)}'" for k in batch)
        query = f"""UPDATE {db_prefix}{table}
                    SET price = CASE {key_column} {cases} END
                    WHERE {key_column} IN ({in_list});"""
        try:
            await _retry(sql_query, query, what=f"updating {table} batch {i // UPDATE_BATCH_SIZE + 1}")
            updated += len(batch)
        except RuntimeError as e:
            logger.error(Fore.RED + str(e))
            failed.extend(batch)
    return updated, failed


def diff_prices(erp_prices: dict[str, float], oc_prices: dict[str, float]) -> dict[str, float]:
    return {
        sku: erp_prices[sku]
        for sku, old in oc_prices.items()
        if sku in erp_prices and round(old, 4) != round(erp_prices[sku], 4)
    }


# ── main ─────────────────────────────────────────────────────────────────────
async def sync_prices(price_list: str, dry_run: bool):
    logger.info(Fore.CYAN + f"fetching prices from ERPNext price list '{price_list}'...")
    erp_prices = await get_erp_selling_prices(price_list)
    logger.info(Fore.CYAN + f"ERPNext items with a price: {len(erp_prices)}")

    oc_products, oc_options = await asyncio.gather(get_opencart_product_prices(), get_opencart_option_prices())
    logger.info(Fore.CYAN + f"OpenCart products: {len(oc_products)}, option values: {len(oc_options)}")

    product_changes = diff_prices(erp_prices, oc_products)
    option_changes = diff_prices(erp_prices, oc_options)
    no_price = [sku for sku in oc_products if sku not in erp_prices]

    for sku, new in product_changes.items():
        logger.info(f"product {sku}: {oc_products[sku]} -> {new}")
    for sku, new in option_changes.items():
        logger.info(f"option {sku}: {oc_options[sku]} -> {new}")

    if dry_run:
        logger.info(Fore.YELLOW + "dry run, nothing was updated")
        updated_p, failed_p, updated_o, failed_o = 0, [], 0, []
    else:
        updated_p, failed_p = await bulk_update_prices("product", "sku", product_changes)
        updated_o, failed_o = await bulk_update_prices("product_option_value", "ciopsku", option_changes)

    logger.info(Fore.CYAN + "Price sync summary:")
    logger.info(Fore.CYAN + f"Products needing update: {len(product_changes)}, options needing update: {len(option_changes)}")
    logger.info(Fore.GREEN + f"Updated products: {updated_p}, updated options: {updated_o}")
    logger.info(Fore.YELLOW + f"OpenCart products with no price in ERPNext (left unchanged): {len(no_price)}")
    if no_price:
        logger.info(Fore.YELLOW + f"{no_price}")
    if failed_p or failed_o:
        logger.error(Fore.RED + f"Failed products: {failed_p}\nFailed options: {failed_o}")


async def main():
    parser = argparse.ArgumentParser(description="Sync ERPNext selling prices to OpenCart")
    parser.add_argument("--price-list", default=DEFAULT_PRICE_LIST, help="ERPNext selling price list name")
    parser.add_argument("--dry-run", action="store_true", help="show changes without updating OpenCart")
    args = parser.parse_args()

    start = time.time()
    try:
        await sync_prices(args.price_list, args.dry_run)
    finally:
        await close_shared_client()
    print(Fore.LIGHTMAGENTA_EX + f"total time {time.time() - start:.2f} seconds.")


if __name__ == "__main__":
    asyncio.run(main())

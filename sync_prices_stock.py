"""
Sync price and stock from ERPNext to OpenCart for the item groups in
app/config/category_configs.py (categoris_names_convertion).

- price: ERPNext "Standard Selling" price list
- stock: ERPNext warehouse "Stores - SHD" (actual_qty - reserved_qty)

It ONLY runs `UPDATE ... SET price / quantity` on products that already exist
in OpenCart (matched by sku). It never inserts or deletes anything.

Run from the project root:
    python sync_prices_stock.py --dry-run   # show changes only, write nothing
    python sync_prices_stock.py             # apply changes
"""
import argparse
import asyncio

from app.config.category_configs import categoris_names_convertion
from app.config.settings import env_settings
from app.services.ERPNext_services.item_service import Item, close_shared_client
from app.utils.db_utils import sql_query

db_prefix = env_settings.DB_PREFIX


def sql_str(value):
    """escape a value for use inside a single-quoted SQL string"""
    return str(value).replace("\\", "\\\\").replace("'", "\\'")


async def get_opencart_products():
    """return {sku: (price, quantity)} for every product in OpenCart"""
    result = await sql_query(f"SELECT sku, price, quantity FROM {db_prefix}product WHERE sku <> '';")
    return {
        row["sku"]: (float(row["price"] or 0), int(row["quantity"] or 0))
        for row in result["sql_data"].get("data", [])
    }


async def main(dry_run):
    item = Item()
    oc_products = await get_opencart_products()
    print(f"OpenCart products: {len(oc_products)}")

    updated, unchanged, not_in_opencart, failed = 0, 0, [], []

    for group in categoris_names_convertion:
        item_codes = await item.get_category_item_codes(group)
        print(f"item group '{group}': {len(item_codes)} items")

        for item_code in item_codes:
            if item_code not in oc_products:
                not_in_opencart.append(item_code)
                continue
            try:
                price = await item.get_item_price(item_code)   # Standard Selling
                qty = await item.get_available_qty(item_code)  # Stores - SHD
                old_price, old_qty = oc_products[item_code]

                sets = []
                # a price of 0 means "no price in ERPNext": keep the OpenCart price
                if price and round(price, 4) != round(old_price, 4):
                    sets.append(f"price = {price:.4f}")
                if qty != old_qty:
                    sets.append(f"quantity = {int(qty)}")

                if not sets:
                    unchanged += 1
                    continue

                print(f"{item_code}: price {old_price} -> {price}, qty {old_qty} -> {qty}")
                if not dry_run:
                    await sql_query(
                        f"UPDATE {db_prefix}product SET {', '.join(sets)} "
                        f"WHERE sku = '{sql_str(item_code)}';"
                    )
                updated += 1
            except Exception as e:
                print(f"failed to sync {item_code}: {e}")
                failed.append(item_code)

    print("Sync summary:" + (" (DRY RUN, nothing written)" if dry_run else ""))
    print(f"Updated: {updated}, unchanged: {unchanged}")
    print(f"Not in OpenCart (skipped): {len(not_in_opencart)} {not_in_opencart}")
    print(f"Failed: {len(failed)} {failed}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Sync price and stock from ERPNext to OpenCart")
    parser.add_argument("--dry-run", action="store_true", help="show changes without writing to OpenCart")
    args = parser.parse_args()

    async def run():
        try:
            await main(args.dry_run)
        finally:
            await close_shared_client()

    asyncio.run(run())

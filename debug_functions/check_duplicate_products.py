import argparse
import asyncio
from app.config.settings import env_settings
from app.utils.db_utils import sql_query


db_prefix = env_settings.DB_PREFIX


async def get_table_columns():
    query = f"SHOW COLUMNS FROM {db_prefix}product;"
    result = await sql_query(query)
    return [row.get("Field") or row.get("field") for row in result.get("sql_data", {}).get("data", [])]


async def column_exists(column_name: str) -> bool:
    columns = await get_table_columns()
    return any(col and col.lower() == column_name.lower() for col in columns)


async def get_creation_column_name() -> str | None:
    possible_columns = ["date_added", "date_created", "created_at", "created"]
    for column_name in possible_columns:
        if await column_exists(column_name):
            return column_name
    return None


async def get_duplicate_values(column_name: str):
    query = f"""
        SELECT {column_name}, COUNT(*) AS duplicate_count
        FROM {db_prefix}product
        GROUP BY {column_name}
        HAVING COUNT(*) > 1
        ORDER BY duplicate_count DESC, {column_name};
    """
    result = await sql_query(query)
    return result.get("sql_data", {}).get("data", [])


async def get_products_for_value(column_name: str, value: str, creation_column: str | None):
    escaped_value = str(value).replace("'", "''")
    select_columns = ["product_id", "sku", "model", "price", "quantity", "status"]
    if creation_column:
        select_columns.append(f"{creation_column} AS creation_time")

    query = f"""
        SELECT {', '.join(select_columns)}
        FROM {db_prefix}product
        WHERE {column_name} = '{escaped_value}'
        ORDER BY product_id;
    """
    result = await sql_query(query)
    return result.get("sql_data", {}).get("data", [])


async def main(column_name: str, creation_column: str | None):
    print(f"Checking duplicate products in {db_prefix}product...")
    print("=" * 80)

    if not await column_exists(column_name):
        available_columns = ", ".join(await get_table_columns())
        raise SystemExit(f"Column '{column_name}' was not found in {db_prefix}product. Available columns: {available_columns}")

    if creation_column is None:
        creation_column = await get_creation_column_name()

    duplicates = await get_duplicate_values(column_name)
    if not duplicates:
        print(f"No duplicates found for column: {column_name}")
        print()
        return

    print(f"Duplicates found for column: {column_name}")
    print("-" * 80)

    for row in duplicates:
        value = row.get(column_name)
        count = row.get("duplicate_count")
        print(f"{column_name}: {value} | duplicate_count: {count}")

        products = await get_products_for_value(column_name, value, creation_column)
        for product in products:
            creation_time = product.get("creation_time")
            print(
                "  - product_id={product_id} | sku={sku} | model={model} | price={price} | quantity={quantity} | status={status} | creation_time={creation_time}".format(
                    product_id=product.get("product_id"),
                    sku=product.get("sku"),
                    model=product.get("model"),
                    price=product.get("price"),
                    quantity=product.get("quantity"),
                    status=product.get("status"),
                    creation_time=creation_time if creation_time is not None else "N/A",
                )
            )
        print()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Find duplicate products in the OpenCart product table")
    parser.add_argument("--column", default="model", help="Column to search for duplicates (default: model)")
    parser.add_argument("--creation-column", default=None, help="Creation timestamp column to display (default: auto-detect)")
    args = parser.parse_args()
    asyncio.run(main(args.column, args.creation_column))

import asyncio
from app.config.settings import env_settings
from app.utils.db_utils import sql_query


db_prefix = env_settings.DB_PREFIX


async def get_creation_column_name() -> str | None:
    query = f"SHOW COLUMNS FROM {db_prefix}product;"
    result = await sql_query(query)
    columns = [row.get("Field") or row.get("field") for row in result.get("sql_data", {}).get("data", [])]

    for column_name in ["date_added", "date_created", "created_at", "created", "date_modified"]:
        if column_name in columns:
            return column_name
    return None


async def get_all_products(creation_column: str | None):
    if creation_column:
        query = f"""
            SELECT sku, {creation_column} AS creation_time
            FROM {db_prefix}product
            ORDER BY {creation_column} DESC, sku;
        """
    else:
        query = f"""
            SELECT sku, NULL AS creation_time
            FROM {db_prefix}product
            ORDER BY sku;
        """

    result = await sql_query(query)
    return result.get("sql_data", {}).get("data", [])


async def main():
    print(f"Listing products from {db_prefix}product...")
    print("=" * 100)

    creation_column = await get_creation_column_name()
    products = await get_all_products(creation_column)

    if not products:
        print("No products found.")
        return

    for product in products:
        creation_time = product.get("creation_time")
        print(
            "sku={sku} | creation_time={creation_time}".format(
                sku=product.get("sku"),
                creation_time=creation_time if creation_time is not None else "N/A",
            )
        )


if __name__ == "__main__":
    asyncio.run(main())

# managers/product_option_manager.py
import re

from app.config.settings import env_settings
from app.utils.logger import get_logger
from app.utils.db_utils import sql_query, get_product_id
from app.services.ERPNext_services.item_service import Item
from app.config.options_configs import *

db_prefix = env_settings.DB_PREFIX
logger = get_logger(__name__)



class OptionAddition:
    def __init__(self, item:Item, payload):
        self.item = item
        self.payload = payload
        
        
    async def create_product_options_values(self):
        try:            
            product_model = self.payload.get("model")
            product_sku = self.payload.get('sku')
            product_id = await get_product_id(product_sku)
            for i in range(4):
                erp_category = await self.item.get_item_category(product_model)
                if erp_category:
                    break
            if erp_category in TV_options_categories:
                installation_option_id = optoins['installation']
                tv_bracket_option_id = optoins['tv_brackets']
                # create options for TV
                await self._main_create_tv_installation_options_values(product_id, installation_option_id, product_model)
                await self._main_create_tv_bracket_options_values(product_id, tv_bracket_option_id, product_model)
                logger.info(f"installation and bracket option added to product {product_model}")

            elif erp_category in AC_options_categories:
                ac_replacement_option_id = optoins['return_old_ac']
                ac_bracket_option_id = optoins['ac_bracket']
                # create options for AC
                product_option_id = await self._create_product_options(product_id, ac_replacement_option_id)
                if product_option_id:
                    await self._create_ac_replacement_values(product_id, ac_replacement_option_id, product_option_id, product_model)
                
                product_option_id = await self._create_product_options(product_id, ac_bracket_option_id)                
                if product_option_id:
                    await self._create_ac_bracket_values(product_id, ac_bracket_option_id, product_option_id, product_model)
                logger.info(f"replacement and bracket option added to product {product_model}")
            else:
                logger.warning(f"no options to create for {product_model} in category {erp_category}")
                return {"option_status":'skipped, no options found'}
            return {"option_status":'added',
                    'message': 'options added successfully'}
        except Exception as e:
            logger.error(f"error in create_product_options\nerror:{e}", exc_info=True)
            await self._delete_options_in_errors(product_id)
            return {"option_status":'failed',
                    'message': 'option addition failed'}
        
    async def _get_option_id(self, option_name)-> int:
        try:
            query = f"SELECT option_id FROM {db_prefix}option_description WHERE name = '{option_name}'"
            result = await sql_query(query)

            if result['sql_data']['count'] == 0:
                logger.warning(f"Option '{option_name}' not found in the database, Please add it.")
                raise ValueError(f"Option '{option_name}' not found in the database, Please add it.")

            return int(result['sql_data']['data'][0]['option_id'])
        except Exception as e:
            logger.error(f"Failed to get option_id for option '{option_name}'", exc_info=True)
            raise RuntimeError(f"error in await self._get_option_id\nerror:{e}")


    async def _main_create_tv_installation_options_values(self, product_id, option_id ,item_code):
        try:
            print(f"creating installation options values for product {item_code}...")
            product_option_id = await self._create_product_options(product_id, option_id)
            if product_option_id:
                await self._create_installaion_option_values(product_id, option_id, product_option_id, item_code)
                print(f"TV installation options values for product {item_code} has been created successfully.")
            
        except Exception as e:
            logger.error(f"error in main_create_tv_installation_options_values for product_id {product_id}\nerror:{e}", exc_info=True)
            raise RuntimeError(f"error in main_create_tv_installation_options_values\nerror:{e}")


    async def _create_product_options(self, product_id, option_id):
        """this function to create options for products with idempotency check"""
        try:        
            product_id = int(product_id)
            option_id = int(option_id)
            
            # ✅ CHECK IF OPTION ALREADY EXISTS
            check_query = f"""
                SELECT product_option_id 
                FROM {db_prefix}product_option 
                WHERE product_id = {product_id} AND option_id = {option_id}
                LIMIT 1
            """
            check_result = await sql_query(check_query)
            if check_result['sql_data']['count'] > 0:
                logger.info(f"Option {option_id} already exists for product {product_id}")
                return int(check_result['sql_data']['data'][0]['product_option_id'])

            insert_query = (
                f"INSERT INTO {db_prefix}product_option (product_id, option_id, required) "
                f"VALUES ({product_id}, {option_id}, 0)"
            )
            result = await sql_query(insert_query)            
            product_option_id = result["sql_data"]["insert_id"]

            return int(product_option_id)
        except Exception as e:
            logger.error(f"Failed to create product option for product {product_id} and option {option_id}", exc_info=True)
            raise RuntimeError(f"error in create_options\nerror:{e}")

    async def _create_installaion_option_values(self, product_id, option_id, product_option_id,item_code):
        try:
            await self._add_paid_installation(product_id, option_id, product_option_id,item_code)
            await self._add_free_installation(product_id, option_id, product_option_id )
        except Exception as e:
            logger.error(f"error in create_installaion_option_values\nerror:{e}")
            raise RuntimeError(f"error in create_installaion_option_values\nerror:{e}")

    async def _add_paid_installation(self, product_id, option_id, product_option_id,item_code): 
        try:
            option_value_id = option_values['installation']['with_installation']
            
            # ✅ CHECK IF VALUE ALREADY EXISTS
            check_query = f"""
                SELECT product_option_value_id 
                FROM {db_prefix}product_option_value 
                WHERE product_option_id = {product_option_id} AND option_value_id = {option_value_id}
                LIMIT 1
            """
            check_result = await sql_query(check_query)
            if check_result['sql_data']['count'] > 0:
                return

            installation_sku = self._get_installation_option_value_name(item_code)
            if installation_sku:
                installation_price = await self.item.get_item_price(installation_sku) 
                installation_qty = 1000000
                insert_query = (
                    f"""INSERT INTO {db_prefix}product_option_value (product_id, option_id, product_option_id, option_value_id, price, points, quantity, ciopsku, subtract) 
                    VALUES ({product_id}, {option_id}, {product_option_id}, {option_value_id}, {installation_price}, {installation_price}, {installation_qty}, '{installation_sku}', 0)"""
                )
                await sql_query(insert_query)
        except Exception as e:
            logger.error(f"Failed to add paid installation option value for product {product_id}", exc_info=True)
            raise RuntimeError(f"error in add_paid_installation\nerror:{e}")

    async def _add_free_installation(self, product_id, option_id, product_option_id): 
        """this function to add the free installation option value for the product if the product has installation option"""
        try:
            option_value_id = option_values['installation']['with_free_installation']
            
            # ✅ CHECK IF VALUE ALREADY EXISTS
            check_query = f"""
                SELECT product_option_value_id 
                FROM {db_prefix}product_option_value 
                WHERE product_option_id = {product_option_id} AND option_value_id = {option_value_id}
                LIMIT 1
            """
            check_result = await sql_query(check_query)
            if check_result['sql_data']['count'] > 0:
                return

            installation_sku = 'Installation TV Free FOR JVC 75 65 55'
            installation_price = 0.0
            installation_qty = 1000000
            insert_query = (
                f"""INSERT INTO {db_prefix}product_option_value (product_id, option_id, product_option_id, option_value_id, price, quantity, ciopsku, subtract) 
                VALUES ({product_id}, {option_id}, {product_option_id}, {option_value_id}, {installation_price}, {installation_qty}, '{installation_sku}', 0)"""
            )
            await sql_query(insert_query)
        except Exception as e:
            logger.error(f"Failed to add free installation option value for product {product_id}", exc_info=True)
            raise RuntimeError(f"error in add_free_installation\nerror:{e}")

    def _get_tv_size(self, item_code):
        try:
            size_match = re.search(r"TV\s+(\d+)", item_code)
            if size_match:
                tv_size = int(size_match.group(1))
                return tv_size
            return 65
        except Exception as e:
            logger.error(f"Failed to get TV size from item_code '{item_code}'", exc_info=True)
            raise RuntimeError(f"error in get_tv_size for {item_code}\nerror:{e}")
        
    def _get_allowed_installation_size(self, tv_size):
        allowed_sizes = [32, 43, 50, 55, 65, 70, 75, 85, 100]
        if tv_size in allowed_sizes:
            return tv_size
        for size in allowed_sizes:
            if tv_size < size :
                return size
        return allowed_sizes[-1]

    def _get_installation_option_value_name(self, item_code):
        try:
            tv_size = self._get_tv_size(item_code)
            if tv_size :
                allowed_size = self._get_allowed_installation_size(tv_size)
                return f'Installation TV {allowed_size}"'
            else:
                logger.warning(f"can't get tv size for {item_code} to create installation option value")
                return None
        except Exception as e:
            logger.error(f"Failed to get installation option value name for item_code '{item_code}'", exc_info=True)
            raise RuntimeError(f"error in get_installation_option_value_name for {item_code}\nerror:{e}")     
        
    def _get_fixed_stand_code(self, item_code):
        try:
            tv_size = self._get_tv_size(item_code)
            if tv_size :
                fixed_stand_code = ""
                if 32 <= tv_size < 55:
                    fixed_stand_code = "STAND SG-808 FB" # 4
                elif 55 <= tv_size <= 75:
                    fixed_stand_code = "STAND SG-809 FB" # 5
                elif tv_size > 75:  
                    fixed_stand_code = "STAND SG-871" # 8
                return fixed_stand_code    
            else:
                logger.warning(f"can't get tv size for {item_code} to create fixed stand option value") 
                return None
        except Exception as e:
            
            raise RuntimeError(f"error in get_fixed_stand_code for {item_code}\nerror:{e}")    

    async def _main_create_tv_bracket_options_values(self, product_id, option_id, item_code):
        try:
            print(f"creating TV bracket options values for product {item_code}...")
            product_option_id = await self._create_product_options(product_id, option_id)
            if product_option_id:
                await self._create_tv_bracket_option_values(product_id, option_id, product_option_id, item_code)
                print(f"TV bracket options values for product {item_code} has been created successfully.")
        except Exception as e:
            logger.error(f"error in main_create_tv_bracket_options_values for product_id {product_id}\nerror:{e}", exc_info=True)
            raise RuntimeError(f"error in main_create_tv_bracket_options_values\nerror:{e}")

    async def _create_tv_bracket_option_values(self, product_id, option_id, product_option_id, item_code):
        try:
            await self._add_tv_fixed_bracket(product_id, option_id, product_option_id, item_code)
            await self._add_tv_moving_bracket(product_id, option_id, product_option_id, item_code)
            await self._add_tv_cart_bracket(product_id, option_id, product_option_id, item_code)
            # add_tv_without_bracket(product_id, option_id, product_option_id, item_code)
            print('TV bracket options values has been created successfully.')
        except Exception as e:
            raise RuntimeError(f"error in create_tv_bracket_option_values\nerror:{e}")

    async def _add_tv_fixed_bracket(self, product_id, option_id, product_option_id, item_code): 
        """this function to add the free installation option value for the product if the product has installation option"""
        try:
            option_value_id = option_values['tv_brakets']['fixed_stand']
            
            # ✅ CHECK IF VALUE ALREADY EXISTS
            check_query = f"""
                SELECT product_option_value_id 
                FROM {db_prefix}product_option_value 
                WHERE product_option_id = {product_option_id} AND option_value_id = {option_value_id}
                LIMIT 1
            """
            check_result = await sql_query(check_query)
            if check_result['sql_data']['count'] > 0:
                return

            sku = self._get_fixed_stand_code(item_code)
            price = await self.item.get_item_price(sku)
            qty = 1000000
            if sku is not None and price is not None and qty is not None:
                insert_query = (
                    f"""INSERT INTO {db_prefix}product_option_value (product_id, option_id, product_option_id, option_value_id, price, points, quantity, ciopsku, subtract) 
                    VALUES ({product_id}, {option_id}, {product_option_id}, {option_value_id}, {price}, {price}, {qty}, '{sku}', 0)"""
                )
                await sql_query(insert_query)
            else:
                logger.error(f"can't add fixed stand option value for {item_code} because sku or price or qty is None")
                raise RuntimeError(f"can't add fixed stand option value for {item_code} because sku or price or qty is None")    
        except Exception as e:
            logger.error(f"error in add_tv_fixed_bracket\nerror:{e}")
            raise RuntimeError(f"error in add_tv_fixed_bracket\nerror:{e}")
        
    async def _add_tv_moving_bracket(self, product_id, option_id, product_option_id, item_code): 
        """this function to add the moving stand option value for the product if the product has tv bracket option"""
        try:
            option_value_id = option_values['tv_brakets']['moving_stand']
            
            # ✅ CHECK IF VALUE ALREADY EXISTS
            check_query = f"""
                SELECT product_option_value_id 
                FROM {db_prefix}product_option_value 
                WHERE product_option_id = {product_option_id} AND option_value_id = {option_value_id}
                LIMIT 1
            """
            check_result = await sql_query(check_query)
            if check_result['sql_data']['count'] > 0:
                return

            sku = 'STAR GOLD MOVING STAND SG-814MTB'
            price = await self.item.get_item_price(sku)
            qty = 1000000
            if sku is not None and price is not None and qty is not None:
                insert_query = (
                    f"""INSERT INTO {db_prefix}product_option_value (product_id, option_id, product_option_id, option_value_id, price, points, quantity, ciopsku, subtract) 
                    VALUES ({product_id}, {option_id}, {product_option_id}, {option_value_id}, {price}, {price}, {qty}, '{sku}', 0)"""
                )
                await sql_query(insert_query)
            else:
                raise RuntimeError(f"can't add_tv_moving_bracket option value for {item_code} because sku or price or qty is None")    
        except Exception as e:
            logger.error(f"error in add_tv_moving_bracket for {item_code}\nerror:{e}")
            raise RuntimeError(f"error in add_tv_moving_bracket\nerror:{e}")

    async def _add_tv_cart_bracket(self, product_id, option_id, product_option_id, item_code): 
        """this function to add the cart stand option value for the product if the product has tv bracket option"""
        try:
            option_value_id = option_values['tv_brakets']['cart_stand']
            
            # ✅ CHECK IF VALUE ALREADY EXISTS
            check_query = f"""
                SELECT product_option_value_id 
                FROM {db_prefix}product_option_value 
                WHERE product_option_id = {product_option_id} AND option_value_id = {option_value_id}
                LIMIT 1
            """
            check_result = await sql_query(check_query)
            if check_result['sql_data']['count'] > 0:
                return

            sku = '50KG Mobile TV Cart (50"-75")'
            price = await self.item.get_item_price(sku)
            qty = 1000000
            if sku is not None and price is not None and qty is not None:
                insert_query = (
                    f"""INSERT INTO {db_prefix}product_option_value (product_id, option_id, product_option_id, option_value_id, price, points, quantity, ciopsku, subtract) 
                    VALUES ({product_id}, {option_id}, {product_option_id}, {option_value_id}, {price}, {price}, {qty}, '{sku}', 0)"""
                )
                await sql_query(insert_query)
            else:
                logger.warning(f"can't add_tv_cart_bracket option value for {item_code} because sku or price or qty is None")
                raise RuntimeError(f"can't add_tv_cart_bracket option value for {item_code} because sku or price or qty is None")    
        except Exception as e:
            logger.error(f"error in add_tv_cart_bracket for item_code {item_code}\nerror:{e}")
            raise RuntimeError(f"error in add_tv_cart_bracket\nerror:{e}")

    async def _create_ac_replacement_values(self, product_id, option_id, product_option_id, item_code):
        
        try:
            old_split_price = await self.item.get_item_price("Old Split A/C")
            old_window_price = await self.item.get_item_price("Old Window A/C")
            await self._add_ac_replacement_values(old_split_price, product_id, option_id, product_option_id, 'Old Split A/C', option_values['return_old_ac']['old_split'], item_code)
            await self._add_ac_replacement_values(old_window_price, product_id, option_id, product_option_id, 'Old Window A/C', option_values['return_old_ac']['old_window'], item_code)
            # add_ac_values_without(product_id, option_id, product_option_id, 'Without Replacement', option_values['return_old_ac']['without_replacement'], item_code)
            print('AC replacement options values has been created successfully.')
        except Exception as e:
            raise RuntimeError(f"error in create_ac_replacement_values\nerror:{e}")

    async def _add_ac_replacement_values(self, option_price, product_id, option_id, product_option_id, sku, option_value_ID, item_code): 
        """this function to add the moving stand option value for the product if the product has tv bracket option"""
        try:
            # ✅ CHECK IF VALUE ALREADY EXISTS
            check_query = f"""
                SELECT product_option_value_id 
                FROM {db_prefix}product_option_value 
                WHERE product_option_id = {product_option_id} AND option_value_id = {option_value_ID}
                LIMIT 1
            """
            check_result = await sql_query(check_query)
            if check_result['sql_data']['count'] > 0:
                return

            price = option_price
            qty = 1000000
            if sku is not None and price is not None and qty is not None:
                insert_query = (
                    f"""INSERT INTO {db_prefix}product_option_value (product_id, option_id, product_option_id, option_value_id, price, price_prefix, quantity, ciopsku, subtract) 
                    VALUES ({product_id}, {option_id}, {product_option_id}, {option_value_ID}, {(abs(price))}, '-', {qty}, '{sku}', 0)"""
                )
                await sql_query(insert_query)
            else:
                logger.warning(f"can't add_ac_replacement_values option value for {item_code} because sku or price or qty is None")
                raise RuntimeError(f"can't add_ac_replacement_values option value for {item_code} because sku or price or qty is None")    
        except Exception as e:
            logger.error(f"error in add_ac_replacement_values\nerror:{e}")
            raise RuntimeError(f"error in add_ac_replacement_values\nerror:{e}")

    async def _create_ac_bracket_values(self, product_id, option_id, product_option_id, item_code):
        try:
            rubber_bracket_price = await self.item.get_item_price("Rubber Bracket")
            steel_bracket_price = await self.item.get_item_price("Steel Bracket")            
            await self._add_ac_bracket_values(rubber_bracket_price , product_id, option_id, product_option_id, 'Rubber Bracket', option_values['ac_bracket']['rubber_bracket'], item_code)
            await self._add_ac_bracket_values(steel_bracket_price, product_id, option_id, product_option_id, 'Steel Bracket', option_values['ac_bracket']['steel_bracket'], item_code)
            # add_ac_values_without(product_id, option_id, product_option_id, 'Without Bracket', option_values['ac_bracket']['without_bracket'], item_code)
            print('AC bracket options values has been created successfully.')
        except Exception as e:
            raise RuntimeError(f"error in create_ac_bracket_values\nerror:{e}")

    async def _add_ac_bracket_values(self, option_price, product_id, option_id, product_option_id, sku, option_value_ID, item_code): 
        """this function to add the moving stand option value for the product if the product has tv bracket option"""
        try:
            # ✅ CHECK IF VALUE ALREADY EXISTS
            check_query = f"""
                SELECT product_option_value_id 
                FROM {db_prefix}product_option_value 
                WHERE product_option_id = {product_option_id} AND option_value_id = {option_value_ID}
                LIMIT 1
            """
            check_result = await sql_query(check_query)
            if check_result['sql_data']['count'] > 0:
                return

            price = option_price
            qty = 1000000
            if sku is not None and price is not None and qty is not None:
                insert_query = (
                    f"""INSERT INTO {db_prefix}product_option_value (product_id, option_id, product_option_id, option_value_id, price, points, quantity, ciopsku, subtract) 
                    VALUES ({product_id}, {option_id}, {product_option_id}, {option_value_ID}, {price}, {price}, {qty}, '{sku}', 0)"""
                )
                await sql_query(insert_query)
            else:
                logger.warning(f"can't add_ac_values_except_without option value for {item_code} because sku or price or qty is None")
                raise RuntimeError(f"can't add_ac_values_except_without option value for {item_code} because sku or price or qty is None")    
        except Exception as e:
            logger.error(f"error in add_ac_values_except_without\nerror:{e}")
            raise RuntimeError(f"error in add_ac_values_except_without\nerror:{e}")


    async def _delete_options_in_errors(self, product_id):
        try:
            product_option_query = f"DELETE FROM {db_prefix}product_option WHERE product_id = {product_id}"
            await sql_query(product_option_query)
            product_option_value_query = f"DELETE FROM {db_prefix}product_option_value WHERE product_id = {product_id}"
            await sql_query(product_option_value_query)
        except Exception as e:
            logger.error(f"error in delete_options_in_errors\nerror:{e}")
            raise RuntimeError(f"error in delete_options_in_errors\nerror:{e}")
        
        
        

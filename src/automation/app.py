from playwright.async_api import async_playwright, Playwright
import asyncio
import os
import shutil
from src.login.standalone_onelogin_auth import OneLoginAuthenticator
from src.utils.settings import USER_DATA_DIR, base_url
from env_data import env 
from src.automation.script import click_button,table_extract 
import time 
import pandas as pd 
import openpyxl
from src.automation.filteredcol import is_zero_like_obj

async def automation_app(playwright: Playwright):


    max_retries = 3
    retry_count = 0
    browser_launched = False

    while retry_count < max_retries and not browser_launched:
        try:
            async with OneLoginAuthenticator(
                    subdomain=env.ONELOGIN_SUBDOMAIN,
                    username=env.ONELOGIN_USERNAME,
                    password=env.ONELOGIN_PASSWORD,
                    client_id=env.ONELOGIN_CLIENT_ID,
                    client_secret=env.ONELOGIN_CLIENT_SECRET,
                    headless=False,
                    user_data_dir=USER_DATA_DIR,
                    enable_extension=True,
                    target_app_url="dummy"
                ) as auth:

                    await auth.authenticate()
                    page = auth.page

                    await page.goto(f"{base_url}3882113") 

                    # Click the "Continue as Practice Staff" button
                    await click_button(page, "Continue as Practice Staff") 

                    browser_launched = True

                    await page.wait_for_timeout(5000)  
            
                    # all_tables = []
                    all_tables = pd.DataFrame()
                    first_table = True  
                    page_number = 1

                    while True:
                        print(f"Scraping page {page_number} ...") 

                        # Extract table
                        table_data = await table_extract(page, "//bills-main-table//div//bills-table//table")
                        if not first_table:
                            table_data = table_data.iloc[1:]  
                        else:
                            first_table = False

                        all_tables = pd.concat([all_tables, table_data], ignore_index=True)

                        try:
                            # next_btn = await page.wait_for_selector("a[data-identifier='pagination-next']", timeout=3000) 
                            next_selector = f"a[data-identifier='pagination-{page_number}']"
                            next_btn = await page.wait_for_selector(next_selector, timeout=3000)
                            li_class = await next_btn.get_attribute("class")
                            is_disabled = li_class and "disabled" in li_class
                        except:
                            print("No more pages. Exiting.")
                            break

                        if is_disabled:
                            print("Reached last page. Stopping.")
                            break

                        # Click Next 
                        await next_btn.scroll_into_view_if_needed()
                        await next_btn.click() 
                    
                        print(f"Scraped page {page_number}, total rows: {len(all_tables)}")


                        # Wait for new rows
                        await page.wait_for_selector("//bills-main-table//div//bills-table//table//tbody//tr")
                        await page.wait_for_timeout(5000) 

                        page_number += 1   

                    str_cols = all_tables.select_dtypes(include='object').columns
                    for col in str_cols:
                        all_tables[col] = all_tables[col].apply(lambda x: ' '.join(str(x).split()) if pd.notnull(x) else x) 
                    print(all_tables)   
  
                    await page.close()   
  

        except Exception as launch_error:
            retry_count += 1
            print('retrying------')   

    for col in all_tables.columns:
        print(f"Column '{col}' has datatype: {all_tables[col].dtype}") 

    zero_like = ['0', '0.0', '0.00', '0 ', ' 0', ' 0.0', '0.000', '']

    filtered_df = all_tables[
        (all_tables['Diagnoses'] == 'Manage') &
        (~all_tables['Charges'].str.strip().isin(zero_like))
    ]

    print(filtered_df) 

    grouped = filtered_df.groupby('Diagnoses')['Charges'].apply(list).reset_index()
    flat_df = grouped.explode('Charges').reset_index(drop=True)

    flat_df.to_excel("C:/Users/hephzibah_digiclarit/template/Report/grouped_manage_charges.xlsx", index=False)
    print("Excel saved as grouped_manage_charges.xlsx")    

async def main():
    async with async_playwright() as playwright:
        await automation_app(playwright)


if __name__ == "__main__":
    asyncio.run(main())

from playwright.async_api import async_playwright, Playwright
import asyncio
import os
import shutil
from src.auth.onelogin_authenticator import OneLoginAuthenticator
from src.utils.settings import USER_DATA_DIR, base_url, OTP_SECRETS_JSON, REPORT_DIR
from src.env_data import env 
from src.otp.otp_generator import generate_otp 
from src.pages.echo_portal.form_selectors import get_tin_options,get_status_options 
from src.pages.echo_portal.data_scraper import Scrape_All_Pages_As_Pandas 
from src.pages.billing_portal.payer_payments import go_to_payer_payments 
from src.pages.billing_portal.transaction_status import search_document_ids 
from src.pages.echo_portal.document_downloader import process_excel_and_download_for_tin,wait_for_table 
import time 
import pandas as pd 
import openpyxl
from datetime import datetime  
import os 
import shutil 
import json 
import logging


async def automation_app(playwright: Playwright, logger: logging.Logger, practice_data: dict, start_date: str, end_date: str): 
    try:

        if os.path.exists(USER_DATA_DIR):
            shutil.rmtree(USER_DATA_DIR)

        os.makedirs(USER_DATA_DIR, exist_ok=True)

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

                        # Use practice data from payload
                        echo_apps = practice_data
                        logger.info(f"Processing {len(echo_apps)} practice(s) from payload") 

                        for app_name, echo_data in echo_apps.items():
                            echo_id = echo_data.get("echo_id")

                            if echo_id:
                                print(f"{app_name} → {echo_id}")

                                # await page.goto(f"{base_url}{echo_id}")  
                                Echo_url = f"{base_url}{echo_id}" 
                                logger.info("Launching browser: Echo %s", Echo_url)
                                print("Visiting:", Echo_url)
                                await page.goto(Echo_url, wait_until="networkidle")
                
                                # Handle Session - Cookies
                                btn = page.locator("#MainContent_btnOverrideSessionYes")
                                try:
                                    await btn.wait_for(state="visible", timeout=20000)
                                    print("Session override popup detected. Clicking 'Yes'...") 
                                    logger.info("Session override popup detected. Clicking 'Yes'...")
                                    await btn.click()
                                    await page.wait_for_load_state("networkidle")
                                    await page.wait_for_timeout(1000)
                                except:
                                    # Button never appeared
                                    pass

                                # Handle OTP

                                with open(OTP_SECRETS_JSON, "r") as f:
                                    otp_secrets = json.load(f)   

                                if app_name in otp_secrets:
                                    otp = await generate_otp(page, app_name)
                                    if otp is None:
                                        print(f"OTP failed for {app_name}, skipping this app.") 
                                        logger.info(f"OTP failed for {app_name}, skipping this app.")
                                        continue
                                    print(f"{app_name} OTP submitted successfully: {otp}") 
                                    logger.info(f"{app_name} OTP submitted successfully: {otp}")
                                else:
                                    print(f"No OTP secret found for {app_name}, skipping.") 
                                    logger.info(f"No OTP secret found for {app_name}, skipping.")
                                    continue

                                browser_launched = True

                                await page.wait_for_timeout(5000)   
                                                    
                                Current_date = datetime.now().strftime("%Y%m%d")
                                # Create practice-specific folder structure
                                REPORT_DIR.mkdir(parents=True, exist_ok=True)
                                practice_folder = REPORT_DIR / app_name
                                practice_folder.mkdir(parents=True, exist_ok=True)
                                
                                # Create PDF subfolder
                                pdf_folder = practice_folder / f"{app_name}_pdf"
                                pdf_folder.mkdir(parents=True, exist_ok=True)
                                
                                # Excel file path in practice folder
                                EXCEL_PATH = practice_folder / f"{app_name.replace(' ', '_')}_{Current_date}.xlsx"

                                # Select TIN  
                                try:
                                    selected, options = await get_tin_options(page)
                                    print("Selected option:", selected)
                                    print("All options:", options)

                                    usable_options = options[1:]   # skip "All TIN"
                                    all_tin_data = []

                                    for opt in usable_options:
                                        print(f"\n--- Processing TIN: {opt} ---") 
                                        logger.info(f"\n--- Processing TIN: {opt} ---")

                                        # Select TIN
                                        await page.select_option("#MainContent_ddlTIN", label=opt)
                                        await page.wait_for_timeout(5000)
                                        await wait_for_table(page, retries=5)


                                        # Select Status = All
                                        await page.select_option("#MainContent_ddlSettlementStatus", label="All")
                                        await page.wait_for_timeout(5000) 
                                        await wait_for_table(page, retries=5)


                                        # Scrape DF for this TIN
                                        print(f"Scraping data for TIN: {opt}") 
                                        logger.info(f"Scraping data for TIN: {opt}")
                                        df = await Scrape_All_Pages_As_Pandas(page, start_date, end_date)

                                        # If DF is empty, skip
                                        if df is None or df.empty:
                                            print(f"No data for TIN {opt}, skipping.")
                                            continue

                                        # Add TIN column
                                        df["TIN"] = opt

                                        # Store DF
                                        all_tin_data.append(df)

                                except Exception as e:
                                    print("Error during TIN loop:", e)

                                # Safety: filter only valid DataFrames
                                valid_dfs = [df for df in all_tin_data if df is not None and not df.empty]

                                if not valid_dfs:
                                    print("No valid DataFrames to save. Excel will not be created.")
                                    return

                                try:
                                    # Ensure practice folder exists (already created above, but double-check)
                                    practice_folder.mkdir(parents=True, exist_ok=True)

                                    # Concatenate all TIN data
                                    final_df = pd.concat(valid_dfs, ignore_index=True)
                                    
                                    # Check if file exists - append if exists, create if not
                                    if os.path.exists(EXCEL_PATH):
                                        try:
                                            # Read existing data
                                            existing_df = pd.read_excel(str(EXCEL_PATH))
                                            # Concatenate with new data
                                            final_df = pd.concat([existing_df, final_df], ignore_index=True)
                                            # Remove duplicates if any (based on all columns)
                                            final_df = final_df.drop_duplicates(keep='last')
                                            print(f"Appending data to existing file: {EXCEL_PATH}")
                                            logger.info(f"Appending data to existing file: {EXCEL_PATH}")
                                        except PermissionError:
                                            print(f"Cannot access {EXCEL_PATH}. The file is open in Excel.")
                                            logger.warning(f"Cannot access {EXCEL_PATH}. The file is open in Excel.")
                                            return
                                        except Exception as e:
                                            print(f"Error reading existing file, creating new file: {e}")
                                            logger.warning(f"Error reading existing file, creating new file: {e}")
                                    else:
                                        print(f"Creating new file: {EXCEL_PATH}")
                                        logger.info(f"Creating new file: {EXCEL_PATH}")
                                    
                                    # Save the final dataframe
                                    final_df.to_excel(str(EXCEL_PATH), index=False)

                                    print("All TIN data saved in Excel file:", EXCEL_PATH) 
                                    logger.info(f"All TIN data saved in Excel file: {EXCEL_PATH}")

                                except Exception as e:
                                    print("Error while concatenating or saving Excel:", e)   

                                # Billing - Id
                                billing_id = echo_data.get("billing_id")  

                                if billing_id:
                                    print(f"{app_name} → {billing_id}")

                                    #Create a new tab
                                    new_page = await page.context.new_page() 
                                    await new_page.goto(f"{base_url}{billing_id}",wait_until="domcontentloaded") #3740255 #ASSC - 3740226 
                                    logger.info(f"Launching browser: billing {base_url}{billing_id}")
                                    await new_page.wait_for_load_state("networkidle")  
                                    await new_page.wait_for_selector("body", state="visible")   

                                    # Check if the button exists 
                                    try:
                                        button = await new_page.wait_for_selector("text='Continue as Practice Staff'")
                                        if button:
                                            await button.click()
                                            print("Clicked 'Continue as Practice Staff'") 
                                            logger.info("Clicked 'Continue as Practice Staff'")
                                        else:
                                            print("Button not found, skipping...")   
                                            logger.info("Button not found, skipping...")
                                    except Exception as e:
                                        print(e)

                                    # Payer Payments
                                    await go_to_payer_payments(new_page)     

                                    # Search document id 
                                    await search_document_ids(new_page,EXCEL_PATH)  

                                    # Logout 
                                    logout_btn_billing = new_page.locator("#app-logout")

                                    if await logout_btn_billing.count() > 0:
                                        print("Logout button found. Clicking logout...") 
                                        logger.info("Logout button found. Clicking logout...")
                                        await logout_btn_billing.click()

                                        # wait 2 seconds after logout
                                        await new_page.wait_for_timeout(2000)

                                        # close the tab
                                        await new_page.close()
                                    else:
                                        print("Logout button not found. Skipping...") 
                                        logger.info("Logout button not found. Skipping...") 

                                    # await page.bring_to_front()     

                                    await page.wait_for_timeout(5000)   

                                    try: 
                                        # Load Excel
                                        df = pd.read_excel(str(EXCEL_PATH))
                                        # df["Download_Status"] = ""  # new column to track download 
                                        if "Download_Status" not in df.columns:
                                            df["Download_Status"] = ""

                                        # Get TINs
                                        _, options = await get_tin_options(page)
                                        tin_list = [opt for opt in options if opt.strip().upper() != "ALL TIN"]

                                        # Loop through TINs
                                        for tin in tin_list:
                                            print(f"\nProcessing downloads for TIN: {tin}")
                                            logger.info(f"\nProcessing downloads for TIN: {tin}")
                                            await page.select_option("#MainContent_ddlTIN", label=tin)
                                            await page.wait_for_load_state("networkidle")
                                            await page.select_option("#MainContent_ddlSettlementStatus", label="All")
                                            await page.wait_for_load_state("networkidle")
                                            await wait_for_table(page, retries=5) 

                                            # Wait for table/data to load fully
                                            await wait_for_table(page, retries=5)

                                            # Download documents for this TIN
                                            await process_excel_and_download_for_tin(page, df, app_name, EXCEL_PATH=EXCEL_PATH, pdf_folder=pdf_folder)

                                        # Retry pending documents once more
                                        pending_df = df[df["Download_Status"] == "Pending"]
                                        if not pending_df.empty:
                                            print("\nRetrying Pending Documents...")
                                            # await process_excel_and_download_for_tin(page, df,app_name, EXCEL_PATH=EXCEL_PATH) 
                                            for tin in tin_list:
                                                print(f"\nRetrying TIN: {tin}")

                                                await page.select_option("#MainContent_ddlTIN", label=tin)
                                                await page.wait_for_load_state("networkidle")

                                                await page.select_option("#MainContent_ddlSettlementStatus", label="All")
                                                await page.wait_for_load_state("networkidle")

                                                await wait_for_table(page, retries=5)

                                                await process_excel_and_download_for_tin(
                                                    page=page,
                                                    df=df,
                                                    app_name=app_name,
                                                    EXCEL_PATH=EXCEL_PATH,
                                                    pdf_folder=pdf_folder
                                                )

                                        # Save final Excel with download status
                                        df.to_excel(str(EXCEL_PATH), index=False) 
                                        print(f"\nUpdated download status saved in the same file: {EXCEL_PATH}") 
                                        logger.info(f"\nUpdated download status saved in the same file: {EXCEL_PATH}")
                    
                                    except Exception as e: 
                                        print("Error during download processing:", e)

                                    # Logout -  ECHO
                                    logout_btn_Echo = page.locator("#btnLogout")

                                    if await logout_btn_Echo.count() > 0:
                                        print("Logout button found. Clicking logout...")
                                        await logout_btn_Echo.click()

                                        # wait 2 seconds after logout
                                        await page.wait_for_timeout(20000)

                                    else:
                                        print("Logout button not found. Skipping...")   
                                else:
                                    print(f"Billing ID missing for {app_name}")
                            else:
                                print(f"Echo ID missing for {app_name}")
                                continue 
                        await page.close()

            except Exception as launch_error:
                retry_count += 1
                print('retrying------')     
                
    except asyncio.CancelledError:
        print("Automation cancelled by user")
        raise  

    finally:
        print("Cleaning up browser resources") 

async def main():
    async with async_playwright() as playwright:
        await automation_app(playwright,logger)


if __name__ == "__main__":
    asyncio.run(main())

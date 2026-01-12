from playwright.async_api import async_playwright, Playwright, expect
import asyncio
import os
import shutil
from pathlib import Path
from typing import Dict, Any

# Configure Prefect BEFORE any imports that might use it
os.environ["PREFECT_API_URL"] = os.getenv("PREFECT_API_URL", "https://prefect.techclarity.in/api")

from prefect import flow, task, get_run_logger

from src.auth.onelogin_authenticator import OneLoginAuthenticator
from src.utils.settings import USER_DATA_DIR, base_url, OTP_SECRETS_JSON, REPORT_DIR, MAX_CONCURRENT_TASKS
from src.env_data import env 
from src.otp.otp_generator import generate_otp
from src.pages.echo_portal.form_selectors import get_tin_options,get_status_options 
from src.pages.echo_portal.data_scraper import Scrape_All_Pages_As_Pandas 
from src.pages.billing_portal.payer_payments import go_to_payer_payments 
from src.pages.billing_portal.transaction_status import search_document_ids 
from src.pages.echo_portal.document_downloader import process_excel_and_download_for_tin, wait_for_table 
import time 
import pandas as pd 
import openpyxl
from datetime import datetime  
import json 
import logging


@task(
    retries=1,
    retry_delay_seconds=10,
    name="Process Single Practice",
    tags=["practice", "automation"],
    task_run_name="practice-{app_name}"
)
async def process_single_practice(
    playwright: Playwright,
    logger: logging.Logger,
    app_name: str,
    echo_data: dict,
    start_date: str,
    end_date: str,
    user_data_dir: str
) -> Dict[str, Any]:
    """
    Prefect Task to process a single practice with its own browser session.
    
    Args:
        playwright: Playwright instance
        logger: Logger instance
        app_name: Practice name
        echo_data: Practice data (echo_id, billing_id)
        start_date: Start date for filtering
        end_date: End date for filtering
        user_data_dir: Base user data directory
        
    Returns:
        Dictionary with processing result
    """
    try:
        echo_id = echo_data.get("echo_id")
        
        if not echo_id:
            logger.error(f"Echo ID missing for {app_name}")
            return {
                "practice": app_name,
                "status": "failed",
                "reason": "echo_id_missing"
            }
        
        # Create practice-specific user data directory inside "playwright user data" folder
        practice_user_data_dir = os.path.join(user_data_dir, f"{app_name.replace(' ', '_').replace('-', '_')}")
        
        # Clean up existing directory if it exists
        if os.path.exists(practice_user_data_dir):
            shutil.rmtree(practice_user_data_dir)
        os.makedirs(practice_user_data_dir, exist_ok=True)
        
        print(f"\n{'='*60}")
        print(f"Starting Practice: {app_name}")
        print(f"{'='*60}")
        logger.info(f"Starting practice: {app_name} → {echo_id}")
        
        # Create practice-specific browser session
        async with OneLoginAuthenticator(
            subdomain=env.ONELOGIN_SUBDOMAIN,
            username=env.ONELOGIN_USERNAME,
            password=env.ONELOGIN_PASSWORD,
            client_id=env.ONELOGIN_CLIENT_ID,
            client_secret=env.ONELOGIN_CLIENT_SECRET,
            headless=False,
            user_data_dir=practice_user_data_dir,
            enable_extension=True,
            target_app_url="dummy"
        ) as auth:
            
            await auth.authenticate()
            page = auth.page
            
            # Navigate to Echo portal
            Echo_url = f"{base_url}{echo_id}"
            logger.info(f"Launching browser: Echo {Echo_url}")
            print(f"Visiting: {Echo_url}")
            await page.goto(Echo_url, wait_until="networkidle") 
                    
            # Handle Session Override
            btn = page.locator("#MainContent_btnOverrideSessionYes")
            try:
                await btn.wait_for(state="visible", timeout=20000)
                print("Session override popup detected. Clicking 'Yes'...")
                logger.info("Session override popup detected. Clicking 'Yes'...")
                await btn.click()
                await page.wait_for_load_state("networkidle")
                await page.wait_for_timeout(1000)
            except:
                pass  
 
            # Handle OTP 
            with open(OTP_SECRETS_JSON, "r") as f:
                otp_secrets = json.load(f)
            
            if app_name not in otp_secrets:
                logger.error(f"No OTP secret found for {app_name}")
                return {
                    "practice": app_name,
                    "status": "failed",
                    "reason": "otp_secret_missing"
                } 
            
             # Screenshot
            folder_name = "screenshot"
            if not os.path.exists(folder_name):
                os.makedirs(folder_name)

            filename = f"{folder_name}/{app_name}.png"
            await page.wait_for_selector("body", state="visible")
            await page.screenshot(path=filename, full_page=True)
            print(f"Screenshot saved to {filename}")
            
            otp = await generate_otp(page, app_name)
            if otp is None:
                logger.error(f"OTP failed for {app_name}")
                return {
                    "practice": app_name,
                    "status": "failed",
                    "reason": "otp_failed"
                }

            # Create practice-specific folder structure
            Current_date = datetime.now().strftime("%Y%m%d")
            REPORT_DIR.mkdir(parents=True, exist_ok=True)
            practice_folder = REPORT_DIR / app_name
            practice_folder.mkdir(parents=True, exist_ok=True)
            
            pdf_folder = practice_folder / f"{app_name}_pdf"
            pdf_folder.mkdir(parents=True, exist_ok=True)
            
            EXCEL_PATH = practice_folder / f"{app_name.replace(' ', '_')}_{Current_date}.xlsx"
            
            # Process TINs and scrape data
            try:
                selected, options = await get_tin_options(page)
                print(f"Selected option: {selected}")
                print(f"All options: {options}")
                logger.info(f"Processing {len(options)-1} TINs for {app_name}")
                
                usable_options = options[1:]  # skip "All TIN"
                all_tin_data = []
                
                for opt in usable_options:
                    print(f"\n--- Processing TIN: {opt} ---")
                    logger.info(f"Processing TIN: {opt}")
                    
                    await page.select_option("#MainContent_ddlTIN", label=opt)
                    await page.wait_for_timeout(5000)
                    await wait_for_table(page, retries=5)
                    
                    await page.select_option("#MainContent_ddlSettlementStatus", label="All")
                    await page.wait_for_timeout(5000)
                    await wait_for_table(page, retries=5)
                    
                    print(f"Scraping data for TIN: {opt}")
                    logger.info(f"Scraping data for TIN: {opt}")
                    df = await Scrape_All_Pages_As_Pandas(page, start_date, end_date)
                    
                    if df is None or df.empty:
                        print(f"No data for TIN {opt}, skipping.")
                        continue
                    
                    df["TIN"] = opt
                    all_tin_data.append(df)
                
            except Exception as e:
                logger.error(f"Error during TIN loop for {app_name}: {e}")
                return {
                    "practice": app_name,
                    "status": "failed",
                    "reason": f"tin_processing_error: {str(e)}"
                }
            
            # Save Excel data
            valid_dfs = [df for df in all_tin_data if df is not None and not df.empty]
            
            if not valid_dfs:
                print(f"No valid DataFrames to save for {app_name}")
                logger.warning(f"No valid DataFrames for {app_name}")
                return {
                    "practice": app_name,
                    "status": "completed",
                    "reason": "no_data_found",
                    "tins_processed": 0
                }
            
            try:
                practice_folder.mkdir(parents=True, exist_ok=True)
                final_df = pd.concat(valid_dfs, ignore_index=True)
                
                if os.path.exists(EXCEL_PATH):
                    try:
                        existing_df = pd.read_excel(str(EXCEL_PATH))
                        final_df = pd.concat([existing_df, final_df], ignore_index=True)
                        final_df = final_df.drop_duplicates(keep='last')
                        print(f"Appending data to existing file: {EXCEL_PATH}")
                        logger.info(f"Appending data to existing file: {EXCEL_PATH}")
                    except PermissionError:
                        logger.error(f"Cannot access {EXCEL_PATH}. File is open.")
                        return {
                            "practice": app_name,
                            "status": "failed",
                            "reason": "excel_file_locked"
                        }
                    except Exception as e:
                        logger.warning(f"Error reading existing file: {e}")
                else:
                    print(f"Creating new file: {EXCEL_PATH}")
                    logger.info(f"Creating new file: {EXCEL_PATH}")
                
                final_df.to_excel(str(EXCEL_PATH), index=False)
                print(f"All TIN data saved: {EXCEL_PATH}")
                logger.info(f"All TIN data saved: {EXCEL_PATH}")
                
            except Exception as e:
                logger.error(f"Error saving Excel for {app_name}: {e}")
                return {
                    "practice": app_name,
                    "status": "failed",
                    "reason": f"excel_save_error: {str(e)}"
                }
            
            # Process Billing if available
            billing_id = echo_data.get("billing_id")
            
            print(f"\n{'='*60}")
            print(f"BILLING CHECK FOR {app_name}")
            print(f"Billing ID: {billing_id}")
            print(f"{'='*60}")
            logger.info(f"Billing ID check for {app_name}: {billing_id}")
            
            if billing_id:
                print(f"{app_name} → Billing ID found: {billing_id}")
                logger.info(f"Processing billing for {app_name}: {billing_id}")
                
                try:
                    new_page = await page.context.new_page()
                    print(f"Opening billing page: {base_url}{billing_id}")
                    await new_page.goto(f"{base_url}{billing_id}", wait_until="domcontentloaded")
                    logger.info(f"Launching billing: {base_url}{billing_id}")
                    await new_page.wait_for_load_state("networkidle")
                    await new_page.wait_for_selector("body", state="visible")
                    print("Billing page loaded successfully")

                    # OTP - Billing  
                    try:
                        otp_locator = new_page.locator("#m2bodyLogin .login-multi-factor-header span")
                        await new_page.wait_for_load_state("domcontentloaded")
                        otp_visible = False
                        for _ in range(10):
                            if await otp_locator.is_visible():
                                otp_visible = True
                                break
                            await new_page.wait_for_timeout(3000) 
                        if otp_visible:
                            print("OTP screen visible")
                            with open(OTP_SECRETS_JSON, "r") as f:
                                otp_secrets = json.load(f)
                                print(f"otp secret by billing {otp_secrets}")
                            print(f" app name: {app_name}")
                            if app_name not in otp_secrets:
                                logger.error(f"No OTP secret found for {app_name}")
                                return {
                                    "practice": app_name,
                                    "status": "failed",
                                    "reason": "otp_secret_missing"
                                }
                                
                            otp = await generate_otp(new_page, app_name)
                            if otp is None:
                                logger.error(f"OTP failed for {app_name}")
                                return {
                                    "practice": app_name,
                                    "status": "failed",
                                    "reason": "otp_failed"
                                }
                                
                            print(f"{app_name} OTP submitted successfully: {otp}")
                            logger.info(f"{app_name} OTP submitted successfully: {otp}")  

                    except Exception as e:
                            print(f"There is no otp for {app_name}") 

                    try:
                        button = await new_page.wait_for_selector("text='Continue as Practice Staff'", timeout=10000)
                        if button:
                            await button.click()
                            print("Clicked 'Continue as Practice Staff'")
                            logger.info("Clicked 'Continue as Practice Staff'")
                    except Exception as e:
                        logger.warning(f"Practice Staff button not found: {e}")
                    
                    print("Navigating to Payer Payments...")
                    await go_to_payer_payments(new_page)
                    print("Payer Payments page loaded")
                    
                    print("Searching document IDs...")
                    await search_document_ids(new_page, EXCEL_PATH)
                    print("Document ID search completed")
                    
                except Exception as billing_error:
                    print(f"ERROR during billing processing: {billing_error}")
                    logger.error(f"Error during billing processing: {billing_error}", exc_info=True)
                    print("Continuing to document download despite billing error...")
                
                # Logout billing (if page still exists)
                try:
                    logout_btn_billing = new_page.locator("#app-logout")
                    if await logout_btn_billing.count() > 0:
                        print("Logging out from billing...")
                        logger.info("Logging out from billing...")
                        await logout_btn_billing.click()
                        await new_page.wait_for_timeout(2000)
                        await new_page.close()
                except Exception as e:
                    logger.warning(f"Error during billing logout: {e}")
                
                await page.wait_for_timeout(5000)
            else:
                print(f"No billing ID provided for {app_name}, skipping billing check")
                logger.warning(f"Billing ID missing for {app_name}")
            
            # Process document downloads (ALWAYS run if billing_id exists, even if billing failed)
            if billing_id:
                
                # Process document downloads
                print(f"\n{'='*60}")
                print(f"STARTING DOCUMENT DOWNLOAD PROCESSING FOR {app_name}")
                print(f"{'='*60}")
                logger.info(f"Starting document download processing for {app_name}")
                
                try:
                    print(f"Reading Excel file: {EXCEL_PATH}")
                    logger.info(f"Reading Excel file: {EXCEL_PATH}")
                    df = pd.read_excel(str(EXCEL_PATH))
                    print(f"Excel file loaded successfully. Rows: {len(df)}")
                    logger.info(f"Excel file loaded: {len(df)} rows")
                    
                    if "Download_Status" not in df.columns:
                        df["Download_Status"] = ""
                        print("Added Download_Status column")
                    
                    print("Getting TIN options from page...")
                    logger.info("Getting TIN options from page...")
                    _, options = await get_tin_options(page)
                    tin_list = [opt for opt in options if opt.strip().upper() != "ALL TIN"]
                    
                    print(f"Found {len(tin_list)} TINs to process")
                    for i, tin in enumerate(tin_list, 1):
                        print(f"  TIN {i}: '{tin}' (type: {type(tin)}, length: {len(tin)})")
                    logger.info(f"Found {len(tin_list)} TINs to process: {tin_list}")
                    
                    # Debug: Show unique TINs in DataFrame
                    if "TIN" in df.columns:
                        unique_tins_in_df = df["TIN"].unique().tolist()
                        print(f"\nDEBUG: DataFrame contains {len(unique_tins_in_df)} unique TIN(s):")
                        for i, tin_val in enumerate(unique_tins_in_df, 1):
                            print(f"  DF TIN {i}: '{tin_val}' (type: {type(tin_val)}, length: {len(str(tin_val))})")
                        logger.info(f"Unique TINs in DataFrame: {unique_tins_in_df}")
                    else:
                        print("WARNING: No TIN column found in DataFrame!")
                        logger.warning("No TIN column found in DataFrame!")
                    
                    if not tin_list:
                        print("WARNING: No TINs found to process!")
                        logger.warning("No TINs found to process!")
                    
                    for tin in tin_list:
                        print(f"\n{'='*50}")
                        print(f"Processing downloads for TIN: {tin}")
                        print(f"{'='*50}")
                        logger.info(f"Processing downloads for TIN: {tin}")
                        
                        print(f"Selecting TIN: {tin}")
                        await page.select_option("#MainContent_ddlTIN", label=tin)
                        await page.wait_for_load_state("networkidle")
                        
                        print("Setting settlement status to 'All'")
                        await page.select_option("#MainContent_ddlSettlementStatus", label="All")
                        await page.wait_for_load_state("networkidle")
                        
                        print("Waiting for table to load...")
                        await wait_for_table(page, retries=5)
                        print("Table loaded successfully")
                        
                        print(f"Calling process_excel_and_download_for_tin for TIN: {tin}")
                        logger.info(f"Calling process_excel_and_download_for_tin for TIN: {tin}")
                        
                        # Filter DataFrame for current TIN
                        print(f"DEBUG: Looking for TIN='{tin}' in DataFrame")
                        print(f"DEBUG: DataFrame TIN column type: {df['TIN'].dtype if 'TIN' in df.columns else 'N/A'}")
                        print(f"DEBUG: Sample TIN values from DF: {df['TIN'].head(3).tolist() if 'TIN' in df.columns and not df.empty else 'N/A'}")
                        
                        # Try exact match first
                        tin_df = df[df["TIN"] == tin].copy() if "TIN" in df.columns else df.copy()
                        
                        # If no exact match and TIN column exists, try to find by extracting just the number
                        if len(tin_df) == 0 and "TIN" in df.columns and not df.empty:
                            print(f"DEBUG: No exact match for '{tin}'. Trying smart matching...")
                            
                            # Extract just the TIN number from the dropdown option (e.g., "823452074" from "823452074 - Practice Name")
                            tin_number = tin.split()[0].strip() if ' ' in tin else tin.strip()
                            print(f"DEBUG: Extracted TIN number: '{tin_number}'")
                            
                            # Try matching with extracted number
                            tin_df = df[df["TIN"].astype(str).str.contains(tin_number, case=False, na=False, regex=False)].copy()
                            print(f"DEBUG: Found {len(tin_df)} rows using smart matching")
                        
                        print(f"Filtered {len(tin_df)} rows for TIN: {tin}")
                        
                        if len(tin_df) == 0:
                            print(f"WARNING: No data found for TIN: {tin}. Skipping download for this TIN.")
                            logger.warning(f"No data found for TIN: {tin}")
                            continue
                        
                        
                        # Process downloads and get updated DataFrame
                        updated_tin_df = await process_excel_and_download_for_tin(
                            page=page,
                            df=tin_df,
                            app_name=app_name,
                            EXCEL_PATH=str(EXCEL_PATH),
                            pdf_folder=pdf_folder
                        )
                        
                        # Update the main DataFrame with the changes
                        if not updated_tin_df.empty:
                            for idx in updated_tin_df.index:
                                df.loc[idx, "Download_Status"] = updated_tin_df.loc[idx, "Download_Status"]
                        
                        print(f"process_excel_and_download_for_tin completed for TIN: {tin}")
                        logger.info(f"Completed downloads for TIN: {tin}")
                    
                    # Retry pending documents
                    pending_df = df[df["Download_Status"] == "Pending"]
                    if not pending_df.empty:
                        print(f"\nRetrying {len(pending_df)} pending documents...")
                        logger.info(f"Retrying {len(pending_df)} pending documents...")
                        for tin in tin_list:
                            print(f"\nRetrying TIN: {tin}")
                            logger.info(f"Retrying TIN: {tin}")
                            
                            await page.select_option("#MainContent_ddlTIN", label=tin)
                            await page.wait_for_load_state("networkidle")
                            await page.select_option("#MainContent_ddlSettlementStatus", label="All")
                            await page.wait_for_load_state("networkidle")
                            await wait_for_table(page, retries=5)
                            
                            # Filter DataFrame for current TIN (with smart matching)
                            tin_pending_df = pending_df[pending_df["TIN"] == tin].copy() if "TIN" in pending_df.columns else pending_df.copy()
                            
                            # If no exact match, try smart matching
                            if len(tin_pending_df) == 0 and "TIN" in pending_df.columns and not pending_df.empty:
                                tin_number = tin.split()[0].strip() if ' ' in tin else tin.strip()
                                tin_pending_df = pending_df[pending_df["TIN"].astype(str).str.contains(tin_number, case=False, na=False, regex=False)].copy()
                            
                            print(f"Retrying {len(tin_pending_df)} pending documents for TIN: {tin}")
                            
                            if len(tin_pending_df) == 0:
                                print(f"No pending documents for TIN: {tin}")
                                continue
                            
                            # Process pending downloads and get updated DataFrame
                            updated_pending_df = await process_excel_and_download_for_tin(
                                page=page,
                                df=tin_pending_df,
                                app_name=app_name,
                                EXCEL_PATH=str(EXCEL_PATH),
                                pdf_folder=pdf_folder
                            )
                            
                            # Update the main DataFrame with the changes
                            if not updated_pending_df.empty:
                                for idx in updated_pending_df.index:
                                    df.loc[idx, "Download_Status"] = updated_pending_df.loc[idx, "Download_Status"]
                            logger.info(f"TIN {tin} retry completed")
                    
                    # Save the updated DataFrame back to Excel
                    try:
                        df.to_excel(str(EXCEL_PATH), index=False)
                        print(f"\nUpdated download status saved: {EXCEL_PATH}")
                        logger.info(f"Updated download status saved: {EXCEL_PATH}")
                    except Exception as excel_save_error:
                        print(f"ERROR saving Excel file: {excel_save_error}")
                        logger.error(f"Error saving Excel file: {excel_save_error}")
                        # Return failure status for this practice
                        return {
                            "practice": app_name,
                            "status": "failed",
                            "reason": f"excel_save_error: {str(excel_save_error)}"
                        }
                    
                except Exception as e:
                    logger.error(f"Error during download processing for {app_name}: {e}", exc_info=True)
                    print(f"ERROR during download processing: {e}")
                
                # Logout Echo
                try:
                    logout_btn_Echo = page.locator("#btnLogout")
                    if await logout_btn_Echo.count() > 0:
                        print("Logging out from Echo...")
                        logger.info("Logging out from Echo...")
                        await logout_btn_Echo.click()
                        await page.wait_for_timeout(20000)
                except Exception as e:
                    logger.warning(f"Error during Echo logout: {e}")
        
        # Cleanup practice-specific directory (keep parent folder)
        try:
            if os.path.exists(practice_user_data_dir):
                shutil.rmtree(practice_user_data_dir)
                logger.info(f"Cleaned up browser data for {app_name}")
        except Exception as e:
            logger.warning(f"Could not cleanup {practice_user_data_dir}: {e}")
        
        print(f"\n{'='*60}")
        print(f"Completed Practice: {app_name}")
        print(f"{'='*60}\n")
        logger.info(f"Completed practice: {app_name}")
        
        return {
            "practice": app_name,
            "status": "success",
            "tins_processed": len(valid_dfs)
        }
        
    except Exception as e:
        logger.error(f"Error processing practice {app_name}: {e}", exc_info=True)
        return {
            "practice": app_name,
            "status": "error",
            "error": str(e)
        }


@flow(
    name="Process All Practices Concurrently",
    log_prints=True,
    flow_run_name="automation-{start_date}-to-{end_date}",
    retries=0,
    retry_delay_seconds=0
)
async def automation_app(playwright: Playwright, logger: logging.Logger, practice_data: dict, start_date: str, end_date: str): 
    """
    Main Prefect Flow to process all practices concurrently.
    Each practice runs in its own browser session with its own task.
    
    Args:
        playwright: Playwright instance
        logger: Logger instance
        practice_data: Dictionary of practice data
        start_date: Start date for filtering
        end_date: End date for filtering
    """
    try:
        from src.utils.settings import MAX_CONCURRENT_PRACTICES
        
        # Create "playwright user data" directory if it doesn't exist
        if not os.path.exists(USER_DATA_DIR):
            os.makedirs(USER_DATA_DIR, exist_ok=True)
            logger.info(f"Created playwright user data directory: {USER_DATA_DIR}")
        
        logger.info(f"Processing {len(practice_data)} practice(s) with max concurrency: {MAX_CONCURRENT_PRACTICES}")
        print(f"\n{'='*80}")
        print(f"STARTING CONCURRENT PROCESSING: {len(practice_data)} PRACTICES")
        print(f"Max Concurrent Practices: {MAX_CONCURRENT_PRACTICES}")
        print(f"{'='*80}\n")
        
        # Create semaphore for concurrency control
        semaphore = asyncio.Semaphore(MAX_CONCURRENT_PRACTICES)
        
        # Create task for each practice
        async def run_practice_with_semaphore(app_name, echo_data):
            async with semaphore:
                return await process_single_practice(
                    playwright=playwright,
                    logger=logger,
                    app_name=app_name,
                    echo_data=echo_data,
                    start_date=start_date,
                    end_date=end_date,
                    user_data_dir=USER_DATA_DIR
                )
        
        # Create all practice tasks
        practice_tasks = [
            run_practice_with_semaphore(app_name, echo_data)
            for app_name, echo_data in practice_data.items()
        ]
        
        # Execute all practices concurrently (limited by semaphore)
        print(f"Starting concurrent execution of {len(practice_tasks)} practices...")
        results = await asyncio.gather(*practice_tasks, return_exceptions=True)
        
        # Aggregate results
        successful = sum(1 for r in results if isinstance(r, dict) and r.get("status") == "success")
        failed = sum(1 for r in results if isinstance(r, dict) and r.get("status") in ["failed", "error"])
        errors = sum(1 for r in results if isinstance(r, Exception))
        
        statistics = {
            "total_practices": len(practice_data),
            "successful": successful,
            "failed": failed,
            "errors": errors
        }
        
        print(f"\n{'='*80}")
        print(f"CONCURRENT PROCESSING COMPLETE")
        print(f"Total Practices: {statistics['total_practices']}")
        print(f"Successful: {statistics['successful']}")
        print(f"Failed: {statistics['failed']}")
        print(f"Errors: {statistics['errors']}")
        print(f"{'='*80}\n")
        
        logger.info(f"Concurrent processing complete: {statistics}")
        
        return statistics
        
    except asyncio.CancelledError:
        print("Automation cancelled by user")
        logger.warning("Automation cancelled by user")
        raise
    
    except Exception as e:
        logger.error(f"Automation failed: {e}", exc_info=True)
        raise
    
    finally:
        print("Cleaning up resources...")
        logger.info("Cleaning up resources")


async def main():
    async with async_playwright() as playwright:
        await automation_app(playwright, logger)


if __name__ == "__main__":
    asyncio.run(main())

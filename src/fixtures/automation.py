from playwright.async_api import async_playwright, Playwright
import asyncio
import os
import shutil
from pathlib import Path
from typing import Dict, Any

# Configure Prefect BEFORE any imports that might use it
os.environ["PREFECT_API_URL"] = os.getenv("PREFECT_API_URL", "http://localhost:4200/api")

from prefect import flow, task

from src.auth.onelogin_authenticator import OneLoginAuthenticator
from src.utils.settings import USER_DATA_DIR, base_url, OTP_SECRETS_JSON, REPORT_DIR, MAX_CONCURRENT_TASKS
from src.env_data import env 
from src.otp.otp_generator import generate_otp 
from src.pages.echo_portal.form_selectors import get_tin_options,get_status_options 
from src.pages.echo_portal.data_scraper import Scrape_All_Pages_As_Pandas 
from src.pages.billing_portal.payer_payments import go_to_payer_payments 
from src.pages.billing_portal.transaction_status import search_document_ids 
from src.pages.echo_portal.document_downloader import find_row_across_pages, wait_for_table 
import time 
import pandas as pd 
import openpyxl
from datetime import datetime  
import json 
import logging


@task(
    retries=2,
    retry_delay_seconds=5,
    name="Process Single Document"
)
async def process_single_document(
    page,
    doc_id: str,
    app_name: str,
    pdf_folder: Path,
    settlement: str,
    status: str,
    df: pd.DataFrame,
    index: int
) -> Dict[str, Any]:
    """
    Process a single document ID - downloads PDF if conditions are met.
    This is a Prefect task that handles individual document processing with retry logic.
    
    Args:
        page: Playwright page object
        doc_id: Document ID to process
        app_name: Application name for file naming
        pdf_folder: Folder to save PDFs
        settlement: Settlement status from DataFrame
        status: Document status from DataFrame
        df: DataFrame to update
        index: Row index in DataFrame
        
    Returns:
        Dictionary with processing result
    """
    try:
        # Skip if already downloaded
        if df.at[index, "Download_Status"] == "Downloaded":
            return {
                "doc_id": doc_id,
                "status": "skipped",
                "reason": "already_downloaded"
            }
        
        # Skip if Nonpayment RA
        if "Nonpayment RA" in doc_id:
            df.at[index, "Download_Status"] = "Skipped"
            return {
                "doc_id": doc_id,
                "status": "skipped",
                "reason": "nonpayment_ra"
            }
        
        # Skip if settlement/status conditions not met
        if settlement.upper() in ["N/A", "NOT CLEARED", ""] or status.upper() != "UNPOSTED":
            df.at[index, "Download_Status"] = "Skipped"
            return {
                "doc_id": doc_id,
                "status": "skipped",
                "reason": "settlement_conditions_not_met"
            }
        
        # Find row across pages (sequential navigation required)
        try:
            row_locator = await find_row_across_pages(page, doc_id)
        except Exception as e:
            print(f"Table error for {doc_id}: {e}")
            df.at[index, "Download_Status"] = "Pending"
            return {
                "doc_id": doc_id,
                "status": "failed",
                "reason": f"table_error: {str(e)}"
            }
        
        if not row_locator:
            df.at[index, "Download_Status"] = "Pending"
            return {
                "doc_id": doc_id,
                "status": "failed",
                "reason": "document_not_found"
            }
        
        # Save PDF in practice-specific PDF folder
        save_path = pdf_folder / f"{app_name.replace(' ', '_')}_{doc_id}.pdf"
        
        # Download with retries
        MAX_ATTEMPTS = 3
        for attempt in range(MAX_ATTEMPTS):
            try:
                async with row_locator.page.expect_download() as download_info:
                    await row_locator.locator("a:has-text('EPP')").click()
                
                download = await download_info.value
                await download.save_as(str(save_path))
                
                df.at[index, "Download_Status"] = "Downloaded"
                print(f"Downloaded: {save_path}")
                
                return {
                    "doc_id": doc_id,
                    "status": "success",
                    "file_path": str(save_path)
                }
                
            except Exception as e:
                print(f"Retry {attempt+1} failed for {doc_id}: {e}")
                if attempt < MAX_ATTEMPTS - 1:
                    await page.wait_for_timeout(3000)
        
        # If all retries failed
        df.at[index, "Download_Status"] = "Pending"
        return {
            "doc_id": doc_id,
            "status": "failed",
            "reason": "download_failed_after_retries"
        }
        
    except Exception as e:
        df.at[index, "Download_Status"] = "Pending"
        return {
            "doc_id": doc_id,
            "status": "error",
            "error": str(e)
        }


@flow(
    name="Process Echo Documents",
    log_prints=True
)
async def process_echo_documents_flow(
    page,
    df: pd.DataFrame,
    app_name: str,
    pdf_folder: Path
) -> Dict[str, Any]:
    """
    Prefect Flow to process Echo documents sequentially.
    Documents are processed one by one because page navigation must be sequential.
    
    Args:
        page: Playwright page object
        df: DataFrame containing document data
        app_name: Application name
        pdf_folder: Folder to save PDFs
        
    Returns:
        Dictionary with processing statistics
    """
    # Ensure PDF folder exists
    pdf_folder = Path(pdf_folder)
    pdf_folder.mkdir(parents=True, exist_ok=True)
    
    # Initialize Download_Status if not present
    if "Download_Status" not in df.columns:
        df["Download_Status"] = ""
    
    # Process documents sequentially (page navigation requires sequential processing)
    results = []
    total = len(df)
    
    print(f"Processing {total} documents for {app_name}")
    
    for index, row in df.iterrows():
        doc_id = str(row["Document ID"]).strip()
        settlement = str(row.get("Settlement", "")).strip()
        status = str(row.get("Status", "")).strip()
        
        # Process document using Prefect task (with automatic retry logic)
        result = await process_single_document(
            page=page,
            doc_id=doc_id,
            app_name=app_name,
            pdf_folder=pdf_folder,
            settlement=settlement,
            status=status,
            df=df,
            index=index
        )
        results.append(result)
    
    # Aggregate results
    successful = sum(1 for r in results if isinstance(r, dict) and r.get("status") == "success")
    failed = sum(1 for r in results if isinstance(r, dict) and r.get("status") in ["failed", "error"])
    skipped = sum(1 for r in results if isinstance(r, dict) and r.get("status") == "skipped")
    
    statistics = {
        "total": total,
        "successful": successful,
        "failed": failed,
        "skipped": skipped
    }
    
    print(f"Processing complete for {app_name}: {statistics}")
    return statistics


async def process_echo_documents(
    page,
    df: pd.DataFrame,
    app_name: str,
    pdf_folder: Path
) -> Dict[str, Any]:
    """
    Entry point function that calls the Prefect flow.
    This is a regular async function (not a Prefect flow) that orchestrates
    the Prefect flow execution for Echo document processing.
    
    Args:
        page: Playwright page object
        df: DataFrame containing document data
        app_name: Application name
        pdf_folder: Folder to save PDFs
        
    Returns:
        Dictionary with processing statistics
    """
    return await process_echo_documents_flow(
        page=page,
        df=df,
        app_name=app_name,
        pdf_folder=pdf_folder
    )


@task(
    retries=1,
    retry_delay_seconds=10,
    name="Process Single Practice"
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
            
            otp = await generate_otp(page, app_name)
            if otp is None:
                logger.error(f"OTP failed for {app_name}")
                return {
                    "practice": app_name,
                    "status": "failed",
                    "reason": "otp_failed"
                }
            
            print(f"{app_name} OTP submitted successfully: {otp}")
            logger.info(f"{app_name} OTP submitted successfully: {otp}")
            
            await page.wait_for_timeout(5000)
            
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
            
            if billing_id:
                print(f"{app_name} → Billing ID: {billing_id}")
                logger.info(f"Processing billing for {app_name}: {billing_id}")
                
                new_page = await page.context.new_page()
                await new_page.goto(f"{base_url}{billing_id}", wait_until="domcontentloaded")
                logger.info(f"Launching billing: {base_url}{billing_id}")
                await new_page.wait_for_load_state("networkidle")
                await new_page.wait_for_selector("body", state="visible")
                
                try:
                    button = await new_page.wait_for_selector("text='Continue as Practice Staff'", timeout=10000)
                    if button:
                        await button.click()
                        print("Clicked 'Continue as Practice Staff'")
                        logger.info("Clicked 'Continue as Practice Staff'")
                except Exception as e:
                    logger.warning(f"Practice Staff button not found: {e}")
                
                await go_to_payer_payments(new_page)
                await search_document_ids(new_page, EXCEL_PATH)
                
                # Logout billing
                logout_btn_billing = new_page.locator("#app-logout")
                if await logout_btn_billing.count() > 0:
                    print("Logging out from billing...")
                    logger.info("Logging out from billing...")
                    await logout_btn_billing.click()
                    await new_page.wait_for_timeout(2000)
                    await new_page.close()
                
                await page.wait_for_timeout(5000)
                
                # Process document downloads
                try:
                    df = pd.read_excel(str(EXCEL_PATH))
                    if "Download_Status" not in df.columns:
                        df["Download_Status"] = ""
                    
                    _, options = await get_tin_options(page)
                    tin_list = [opt for opt in options if opt.strip().upper() != "ALL TIN"]
                    
                    for tin in tin_list:
                        print(f"\nProcessing downloads for TIN: {tin}")
                        logger.info(f"Processing downloads for TIN: {tin}")
                        await page.select_option("#MainContent_ddlTIN", label=tin)
                        await page.wait_for_load_state("networkidle")
                        await page.select_option("#MainContent_ddlSettlementStatus", label="All")
                        await page.wait_for_load_state("networkidle")
                        await wait_for_table(page, retries=5)
                        
                        stats = await process_echo_documents(
                            page=page,
                            df=df,
                            app_name=app_name,
                            pdf_folder=pdf_folder
                        )
                        logger.info(f"TIN {tin} processing stats: {stats}")
                    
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
                            
                            retry_stats = await process_echo_documents(
                                page=page,
                                df=df,
                                app_name=app_name,
                                pdf_folder=pdf_folder
                            )
                            logger.info(f"TIN {tin} retry stats: {retry_stats}")
                    
                    df.to_excel(str(EXCEL_PATH), index=False)
                    print(f"\nUpdated download status saved: {EXCEL_PATH}")
                    logger.info(f"Updated download status saved: {EXCEL_PATH}")
                    
                except Exception as e:
                    logger.error(f"Error during download processing for {app_name}: {e}")
                
                # Logout Echo
                logout_btn_Echo = page.locator("#btnLogout")
                if await logout_btn_Echo.count() > 0:
                    print("Logging out from Echo...")
                    await logout_btn_Echo.click()
                    await page.wait_for_timeout(20000)
            else:
                logger.warning(f"Billing ID missing for {app_name}")
        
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
    log_prints=True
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

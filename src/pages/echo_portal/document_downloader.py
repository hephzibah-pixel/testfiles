from playwright.sync_api import sync_playwright 
import pandas as pd
from datetime import datetime  
import os
from pathlib import Path
from src.utils.settings import DOWNLOAD_DIR


# wait  for tables to fully loaded

async def wait_for_table(page, retries=5):
    for attempt in range(retries):
        try:
            await page.wait_for_selector("#MainContent_gvParent", timeout=3000)
            await page.wait_for_selector("#MainContent_gvParent tr", timeout=3000)
            await page.wait_for_timeout(5000)
            return True
        except Exception:
            print(f"Table not loaded yet, retry {attempt + 1}/{retries}")
            await page.wait_for_timeout(3000)
    raise Exception("Table did not load after multiple attempts") 


# find rows across pages 

async def find_row_across_pages(page, doc_id):
    page_number = 1

    while True:
        print(f"\n--- Searching Page {page_number} for {doc_id} ---")
        await wait_for_table(page, retries=5)

        rows = page.locator("#MainContent_gvParent tbody tr")
        row_count = await rows.count()
        if row_count <= 1:  # only header exists
            await page.wait_for_timeout(3000)
            row_count = await rows.count()

        for i in range(row_count):
            row = rows.nth(i)
            cell_text = await row.inner_text()
            cell_text = " ".join(cell_text.split())
            if doc_id.strip() in cell_text:
                print(f"Found Document ID {doc_id} on page {page_number}")
                return row

        # Check next page
        next_page_number = page_number + 1
        next_page_link = page.locator("tr[align='center'] a").filter(has_text=str(next_page_number))
        if await next_page_link.count() == 0:
            print(f"Document ID {doc_id} not found in any page.")
            return None

        await next_page_link.first.click()
        await page.wait_for_load_state("networkidle")
        await page.wait_for_timeout(5000)
        page_number += 1

# Get  All Tin Options

# async def get_tin_options(page):
#     dropdown = page.locator("#MainContent_ddlTIN", timeout=30000)
#     options = [await opt.inner_text() for opt in await dropdown.all()]
#     selected = await page.locator("#MainContent_ddlTIN").input_value()
#     return selected, options

# Main Download Function per TIN
async def process_excel_and_download_for_tin(page, df, app_name, EXCEL_PATH, pdf_folder=None):
    MAX_ATTEMPTS = 3
    
    # If pdf_folder is not provided, derive it from EXCEL_PATH
    if pdf_folder is None:
        practice_folder = Path(EXCEL_PATH).parent
        pdf_folder = practice_folder / f"{app_name}_pdf"
    
    # Ensure PDF folder exists
    pdf_folder = Path(pdf_folder)
    pdf_folder.mkdir(parents=True, exist_ok=True)

    # Ensure Download_Status column exists in excel 
    excel_df = pd.read_excel(EXCEL_PATH) 
    print(f"excel_df:{excel_df}")
    print(f"excel_df index: {excel_df.index.tolist()}")
    print(f"excel_df shape: {excel_df.shape}")
    
    if "Download_Status" not in excel_df.columns:
        excel_df["Download_Status"] = "" 
        print(f"excel_df.columns {excel_df.columns}")
    
    # Reset index to ensure it matches df index
    excel_df = excel_df.reset_index(drop=True)
    print(f"After reset - excel_df index: {excel_df.index.tolist()}")

    for index, row in df.iterrows():
        doc_id = str(row["Document ID"]).strip()
        settlement = str(row["Settlement"]).strip()
        status = str(row["Status"]).strip() 


        # Skip already downloaded documents
        if df.at[index, "Download_Status"] == "Downloaded":
            print(f"Skipping already downloaded document: {doc_id}")
            continue

        # Check if document should be skipped
        if "Nonpayment RA" in doc_id:
            df.at[index, "Download_Status"] = "Skipped"
            # UPDATE BOTH DATAFRAMES - use exact index match
            excel_df.loc[index, "Download_Status"] = "Skipped"
            excel_df.to_excel(EXCEL_PATH, index=False)
            print(f"Skipped document {doc_id} due to Nonpayment RA")
            continue

        if settlement.upper() in ["N/A", "NOT CLEARED", ""] or status.upper() != "UNPOSTED":
            df.at[index, "Download_Status"] = "Skipped"
            # UPDATE BOTH DATAFRAMES - use exact index match
            excel_df.loc[index, "Download_Status"] = "Skipped"
            excel_df.to_excel(EXCEL_PATH, index=False)
            print(f"Skipped document {doc_id} due to status: {status}")
            continue

        # Try to find the document row
        row_locator = None
        try:
            row_locator = await find_row_across_pages(page, doc_id)
        except Exception as e:
            print(f"Table error for {doc_id}: {e}")
            df.at[index, "Download_Status"] = "Pending"
            # UPDATE BOTH DATAFRAMES - use exact index match
            excel_df.loc[index, "Download_Status"] = "Pending" 
            excel_df.to_excel(EXCEL_PATH, index=False)
            print(f"Marked document {doc_id} as Pending due to table error")
            continue

        if not row_locator:
            df.at[index, "Download_Status"] = "Pending"
            # UPDATE BOTH DATAFRAMES - use exact index match
            excel_df.loc[index, "Download_Status"] = "Pending"
            excel_df.to_excel(EXCEL_PATH, index=False)
            print(f"Marked document {doc_id} as Pending - row not found")
            continue
            

        # Save PDF in practice-specific PDF folder
        save_path = pdf_folder / f"{app_name.replace(' ', '_')}_{doc_id}.pdf"

        # Attempt download with retries
        download_successful = False
        for attempt in range(MAX_ATTEMPTS):
            try:
                async with row_locator.page.expect_download() as download_info:
                    await row_locator.locator("a:has-text('EPP')").click()

                download = await download_info.value
                await download.save_as(str(save_path))

                df.at[index, "Download_Status"] = "Downloaded"
                print(f"Downloaded: {save_path}")
                download_successful = True
                break

            except Exception as e:
                print(f"Retry {attempt+1} failed for {doc_id}: {e}")
                await page.wait_for_timeout(3000)

        # If download failed after all attempts, mark as pending
        if not download_successful:
            df.at[index, "Download_Status"] = "Pending"
            # UPDATE BOTH DATAFRAMES - use exact index match
            excel_df.loc[index, "Download_Status"] = "Pending" 
            excel_df.to_excel(EXCEL_PATH, index=False)
            print(f"Marked document {doc_id} as Pending - download failed")
            continue
        
        # If download was successful, save downloaded status to Excel
        if download_successful:
            # UPDATE BOTH DATAFRAMES - use exact index match
            df.at[index, "Download_Status"] = "Downloaded"
            excel_df.loc[index, "Download_Status"] = "Downloaded" 
            excel_df.to_excel(EXCEL_PATH, index=False)
            print(f"Marked document {doc_id} as Downloaded")
            continue
    
    # Save the final state of excel_df to ensure all changes are persisted
    excel_df.to_excel(EXCEL_PATH, index=False)
    print(f"\nAll download statuses have been saved to Excel: {EXCEL_PATH}")
    
    # Return the updated df so the calling function can use it
    return df

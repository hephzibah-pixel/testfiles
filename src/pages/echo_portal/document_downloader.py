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

async def get_tin_options(page):
    dropdown = page.locator("#MainContent_ddlTIN option")
    options = [await opt.inner_text() for opt in await dropdown.all()]
    selected = await page.locator("#MainContent_ddlTIN").input_value()
    return selected, options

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

    for index, row in df.iterrows():
        doc_id = str(row["Document ID"]).strip()
        settlement = str(row["Settlement"]).strip()
        status = str(row["Status"]).strip()

        if df.at[index, "Download_Status"] == "Downloaded":
            continue

        if "Nonpayment RA" in doc_id:
            df.at[index, "Download_Status"] = "Skipped"
            continue

        if settlement.upper() in ["N/A", "NOT CLEARED", ""] or status.upper() != "UNPOSTED":
            df.at[index, "Download_Status"] = "Skipped"
            continue

        # row_locator = await find_row_across_pages(page, doc_id) 
        try:
            row_locator = await find_row_across_pages(page, doc_id)
        except Exception as e:
            print(f"Table error for {doc_id}: {e}")
            df.at[index, "Download_Status"] = "Pending"
            continue 

        if not row_locator:
            df.at[index, "Download_Status"] = "Pending"
            continue

        # Save PDF in practice-specific PDF folder
        save_path = pdf_folder / f"{app_name.replace(' ', '_')}_{doc_id}.pdf"

        for attempt in range(MAX_ATTEMPTS):
            try:
                async with row_locator.page.expect_download() as download_info:
                    await row_locator.locator("a:has-text('EPP')").click()

                download = await download_info.value
                await download.save_as(str(save_path))

                df.at[index, "Download_Status"] = "Downloaded"
                print(f"Downloaded: {save_path}")
                break

            except Exception as e:
                print(f"Retry {attempt+1} failed for {doc_id}: {e}")
                await page.wait_for_timeout(3000)

        if df.at[index, "Download_Status"] != "Downloaded":
            df.at[index, "Download_Status"] = "Pending"
            continue
    
    # Save updated DataFrame back to Excel after processing all documents
    try:
        # Reload the full Excel file
        full_df = pd.read_excel(str(EXCEL_PATH))
        
        # Update the rows that were processed
        for index, row in df.iterrows():
            # Find matching row in full_df by Document ID
            doc_id = str(row["Document ID"]).strip()
            mask = full_df["Document ID"].astype(str).str.strip() == doc_id
            if mask.any():
                full_df.loc[mask, "Download_Status"] = row["Download_Status"]
        
        # Save back to Excel
        full_df.to_excel(str(EXCEL_PATH), index=False)
        print(f"\nDownload status saved to Excel: {EXCEL_PATH}")
    except Exception as e:
        print(f"Error saving Excel file: {e}")

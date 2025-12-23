from playwright.sync_api import sync_playwright 
from openpyxl import load_workbook 
from datetime import datetime  
import os 


async def search_document_ids(page,excel_path):

    # 1. Load Excel file  
    Current_date = datetime.now().strftime("%Y%m%d")
    # Convert Path object to string if needed
    excel_path_str = str(excel_path)
    wb = load_workbook(excel_path_str)
    sheet = wb.active

    # Ensure Status column exists (Column I)
    if sheet["I1"].value != "Status":
        sheet["I1"].value = "Status"

    # 2. Read Document IDs from column C (index 2)
    document_ids = []
    for row in sheet.iter_rows(min_row=2):
        doc_id = row[1].value
        if doc_id:
            document_ids.append(str(doc_id))

    # 3. Locators
    search_box = page.locator("input[formcontrolname='searchDisplay']")
    search_button = page.locator("button.search-icon-btn-active")

    # 4. Loop through each Document ID
    for row_idx, doc_id in enumerate(document_ids, start=2):
        print(f"Searching for Document ID: {doc_id}")

        # Clear + type
        await search_box.fill("")
        await search_box.fill(doc_id)
        # await search_box.dispatch_event("input") 
        await page.keyboard.press("Tab")
        await search_button.click() 
        await page.wait_for_timeout(2000)

        # Wait for results OR empty state
        try:
            await page.wait_for_selector(
                "#payerChecksTable, tbody tr, .no-results, .empty-state",
                timeout=30000
            )
        except:
            print("Timeout waiting for results. Marking UNPOSTED.")
            sheet[f"I{row_idx}"].value = "UNPOSTED"
            continue

        # Check if table exists
        table = page.locator("#payerChecksTable")

        if await table.count() == 0:
            print("Table NOT found. Marking UNPOSTED.")
            sheet[f"I{row_idx}"].value = "UNPOSTED"
            continue

        # Check tbody rows
        rows = table.locator("tbody tr")
        row_count = await rows.count()

        if row_count == 0:
            print("No rows in table. Marking UNPOSTED.")
            sheet[f"I{row_idx}"].value = "UNPOSTED"
            continue

        # Check for Posted status
        posted_found = False
        for i in range(row_count):
            status_span = rows.nth(i).locator("posting-status span")
            if await status_span.count() > 0:
                status_text = (await status_span.inner_text()).strip().lower()
                if status_text == "posted":
                    posted_found = True
                    break

        if posted_found:
            print("Status: POSTED")
            sheet[f"I{row_idx}"].value = "POSTED"
        else:
            print("Status: UNPOSTED")
            sheet[f"I{row_idx}"].value = "UNPOSTED"

    # Save Excel
    wb.save(excel_path_str)
    print("\nExcel updated successfully.")
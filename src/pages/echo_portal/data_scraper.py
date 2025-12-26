from playwright.sync_api import sync_playwright 
import pandas as pd 
from datetime import datetime  
import os 

async def Scrape_Table(page):
    # Scope inside the main div
    main_div = page.locator("div.main")

    # Locate the table inside the main div
    table = main_div.locator("#MainContent_gvParent")

    # FIX: Ensure table is visible even when screen is minimized
    await table.scroll_into_view_if_needed()

    # Headers
    headers = await table.locator("tbody tr th").all_inner_texts()

    # Rows
    rows = table.locator("tbody tr")
    row_count = await rows.count()

    extracted_rows = []

    for i in range(row_count):
        row = rows.nth(i)
        cells = await row.locator("td").all_inner_texts()

        # Detect ASP.NET "No data" row
        if len(cells) == 1:
            text = cells[0].strip().lower()
            if "no" in text or "empty" in text or "not found" in text:
                print("No data found on this page")
                extracted_rows.append(["No data"])
                continue

        if cells:
            extracted_rows.append(cells)

    return headers, extracted_rows  

async def Scrape_All_Pages_As_Pandas(page, start_date: str, end_date: str):
    all_rows = []
    final_headers = None
    page_number = 1

    while True:
        print(f"\n--- Scraping Page {page_number} ---")

        # Scrape table for this page
        headers, rows = await Scrape_Table(page)

        if final_headers is None:
            final_headers = headers if headers else ["Message"]

        all_rows.extend(rows) 

        # Determine next page number
        next_page = str(page_number + 1)

        # 1. Wait for the table to finish rendering
        await page.wait_for_selector("#MainContent_gvParent", timeout=30000)

        # 2. Wait for ANY pagination row to appear
        await page.wait_for_selector("tr[align='center'] td[colspan='7'] table tr", timeout=30000)

        # 3. Select ONLY the visible pagination row
        pagination_row = page.locator(
            "tr[align='center'] td[colspan='7'] table tr"
        ).filter(has=page.get_by_role("link"))

        # 4. Try to find the next page link
        link = pagination_row.get_by_role("link", name=next_page, exact=True)

        # 5. Wait until the link is actually ready
        try:
            await link.wait_for(state="visible", timeout=5000)
        except:
            # print(f"Page {next_page} not ready yet. Retrying...")
            # await page.wait_for_timeout(1500) 
            
            # break  # retry the loop 
            print(f"Page {next_page} not ready yet.") 
            await page.wait_for_timeout(1500) 
            print("Moving back to Page 1 before stopping...")

            # Move back to Page 1 using __doPostBack
            await page.wait_for_function("typeof __doPostBack === 'function'")
            await page.evaluate(
                "__doPostBack('ctl00$MainContent$gvParent','Page$1')"
            )

            # Wait for grid to reload
            await page.wait_for_selector("#MainContent_gvParent", timeout=30000)

            print("Returned to Page 1. Stopping pagination loop.")
            break

        # 6. Click the next page
        print(f"Navigating to page {next_page}")
        await link.click()

        # 7. Wait for the table to reload after postback
        await page.wait_for_load_state("domcontentloaded")
        await page.wait_for_selector("#MainContent_gvParent", timeout=30000)

        # 8. Confirm the new page number is present
        await page.wait_for_selector(f"text='{next_page}'", timeout=30000)

        # 9. Small hydration buffer
        await page.wait_for_timeout(800)

        page_number += 1

    # Convert to DataFrame
    df = pd.DataFrame(all_rows, columns=final_headers)

    # Clean column names
    df.columns = df.columns.str.replace("▼", "", regex=False).str.strip()

    # Expected columns from the portal
    expected_cols = [
        "Production Date of Document",
        "Document ID",
        "Payor",
        "Payment Amount",
        "Image of Document",
        "Settlement"
    ]

    # Add missing columns
    for col in expected_cols:
        if col not in df.columns:
            df[col] = None

    # Reorder
    df = df[expected_cols]

    # Convert date column
    df["ParsedDate"] = pd.to_datetime(
        df["Production Date of Document"],
        format="%m-%d-%Y",
        errors="coerce"
    )

    # Remove invalid dates
    df = df[df["ParsedDate"].notna()]

    # Date range filter using provided dates
    start = pd.to_datetime(start_date, format="%m-%d-%Y", errors="coerce")
    end   = pd.to_datetime(end_date, format="%m-%d-%Y", errors="coerce")
    
    if pd.isna(start) or pd.isna(end):
        print(f"Warning: Invalid date format. Using all data. start_date={start_date}, end_date={end_date}")
    else:
        df = df[(df["ParsedDate"] >= start) & (df["ParsedDate"] <= end)]

    print("\nFILTERED DATAFRAME:")
    print(df)

    return df











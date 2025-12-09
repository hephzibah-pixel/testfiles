from playwright.async_api import Page,expect
import pandas as pd
from playwright.async_api import TimeoutError 

async def click_button(page: Page, button_text: str):
    await page.wait_for_selector(f"text='{button_text}'")
    await page.click(f"text='{button_text}'")

async def table_extract(page: Page,table_locator: str): 

    try:
        await page.wait_for_selector(table_locator)
    except TimeoutError:
        print("Table did not appear!")
        return None


    table = page.locator(table_locator)

    header_data = []
    thead = table.locator("thead")
    if await thead.count() > 0:
        first_tr = thead.locator("tr").first
        ths = await first_tr.locator("th").all()
        
        header_data = []
        for th in ths:
            div = th.locator("div")
            if await div.count() > 0:
                text = await div.inner_text()
            else:
                text = await th.inner_text()  
            header_data.append(text.strip()) 

    body_data = []
    tbody = table.locator("tbody")

    if await tbody.count() > 0:
        trs = await tbody.locator("tr").all()

        for tr in trs:
            tds = await tr.locator("td").all()
            row = [await td.inner_text() for td in tds]
            body_data.append(row)

    df = pd.DataFrame(body_data, columns=header_data if header_data else None)

    print(df)
    return df




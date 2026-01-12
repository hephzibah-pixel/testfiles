from playwright.sync_api import sync_playwright 

async def get_tin_options(page):
    tin_select = page.locator("#MainContent_ddlTIN")
    await tin_select.wait_for(timeout=30000)
    all_options = await tin_select.locator("option").all_inner_texts()

    selected_value = await tin_select.input_value()

    selected_text = await tin_select.locator(
        f"option[value='{selected_value}']"
    ).inner_text()

    return selected_text, all_options


async def get_status_options(page):  

    status_select = page.locator("#MainContent_ddlSettlementStatus") 
    
    status_text = await status_select.locator("option[selected]").inner_text()

    all_options_Status = await status_select.locator("option").all_inner_texts()

    return status_text, all_options_Status
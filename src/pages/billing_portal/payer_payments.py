from playwright.async_api import async_playwright  

async def go_to_payer_payments(page):

    print("Waiting for Financials tab...")

    await page.wait_for_selector(":light(#financialsNavTab)", timeout=60000)

    print("Financials tab detected. Current URL:", page.url)

    # Hover the Financials tab
    await page.locator(":light(#financialsNavTab)").hover()
    await page.wait_for_timeout(1000)

    # Click Payer Payments
    await page.locator(":light(a#financialsNavTab\\.payerPayments)").click()
    await page.wait_for_timeout(3000)

    print("SUCCESS: Payer Payments clicked.")

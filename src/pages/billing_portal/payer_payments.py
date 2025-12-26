from playwright.async_api import async_playwright  

async def go_to_payer_payments(page):

    print("Waiting for Financials tab...")

    await page.wait_for_selector(":light(#financialsNavTab)", timeout=30000)

    print("Financials tab detected. Current URL:", page.url)

    # Strategy 1: Try to hover on parent and click in one smooth motion
    try:
        # Hover the Financials tab to open dropdown
        await page.locator(":light(#financialsNavTab)").hover(timeout=30000)
        await page.wait_for_timeout(500)
        
        # Wait for the dropdown item to be visible
        await page.wait_for_selector(":light(a#financialsNavTab\\.payerPayments)", state="visible", timeout=10000)
        
        # Move mouse directly to the target element (this keeps dropdown open)
        await page.locator(":light(a#financialsNavTab\\.payerPayments)").hover(timeout=10000)
        await page.wait_for_timeout(300)
        
        # Click Payer Payments
        await page.locator(":light(a#financialsNavTab\\.payerPayments)").click(timeout=10000)
        await page.wait_for_timeout(3000)
        
        print("SUCCESS: Payer Payments clicked.")
        return
        
    except Exception as e:
        print(f"Strategy 1 failed: {e}. Trying force click...")
    
    # Strategy 2: Force click if normal click fails
    try:
        await page.locator(":light(#financialsNavTab)").hover(timeout=30000)
        await page.wait_for_timeout(1000)
        await page.locator(":light(a#financialsNavTab\\.payerPayments)").click(force=True, timeout=10000)
        await page.wait_for_timeout(3000)
        print("SUCCESS: Payer Payments clicked (force).")
        return
        
    except Exception as e:
        print(f"Strategy 2 failed: {e}. Trying JavaScript click...")
    
    # Strategy 3: Use JavaScript click as last resort
    try:
        await page.locator(":light(#financialsNavTab)").hover(timeout=30000)
        await page.wait_for_timeout(1000)
        await page.evaluate("""
            document.querySelector('#financialsNavTab\\\\.payerPayments').click();
        """)
        await page.wait_for_timeout(3000)
        print("SUCCESS: Payer Payments clicked (JavaScript).")
        
    except Exception as e:
        print(f"All strategies failed: {e}")
        raise


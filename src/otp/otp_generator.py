
import json
import pyotp
import os
import time 
from src.utils.settings import OTP_SECRETS_JSON

async def generate_otp(page, app_name): 
    
    # otp_file_path = "src/Data/otp_secrets.json"

    if not OTP_SECRETS_JSON.exists():
        print("OTP secret file not found.")
        return None

    with open(OTP_SECRETS_JSON, "r") as f:
        secrets = json.load(f)

    # secret = list(secrets.values())[0] 
    secret = secrets.get(app_name)
    if not secret:
        print(f"No OTP secret found for {app_name}")
        return None
    totp = pyotp.TOTP(secret)

    # Sync with the next 30-second window
    time_remaining = totp.interval - (time.time() % totp.interval)

    # If less than 5 seconds left, wait for the next cycle
    if time_remaining < 5:
        print(f"Waiting {int(time_remaining)} seconds for next OTP window...")
        await page.wait_for_timeout(int(time_remaining * 1000))

    # Generate fresh OTP
    otp = totp.now()
    print(f"Generated OTP: {otp}")

    # Type immediately
    await page.fill('//*[@id="MainContent_txtTOTP"]', "")
    await page.type('//*[@id="MainContent_txtTOTP"]', otp, delay=20)

    # Submit immediately
    await page.click('#MainContent_btnTOTPSubmit')

    # Wait for response
    await page.wait_for_timeout(1000)

    # Retry once if needed
    if await page.locator("text=Invalid Verification Code").is_visible():
        print("OTP rejected. Retrying with fresh OTP...")

        otp = totp.now()
        await page.fill('//*[@id="MainContent_txtTOTP"]', "")
        await page.type('//*[@id="MainContent_txtTOTP"]', otp, delay=20)
        await page.click('#MainContent_btnTOTPSubmit')
        await page.wait_for_timeout(1000)

        if await page.locator("text=Invalid Verification Code").is_visible():
            print("OTP failed again.")
            return None

    print("OTP submitted successfully.")
    return otp

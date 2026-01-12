
import json
import time
import pyotp
import logging 
import os
import time
from src.utils.settings import OTP_SECRETS_JSON

logger = logging.getLogger(__name__)


# -----------------------------
# Detect NORMAL vs BILLING
# -----------------------------
async def detect_purpose(page) -> str:
    current_url = page.url.lower() 
    print(current_url)

    if "providerpayments.com/login.aspx" in current_url:
        return "Echo"
   
    return "Billing"


# -----------------------------
# Generate & submit OTP 
#------------------------------

async def generate_otp(page, app_name: str) -> str | None:    
    if not OTP_SECRETS_JSON.exists():
        print("OTP secret file not found.")
        return None

    with open(OTP_SECRETS_JSON, "r") as f:
        secrets = json.load(f) 
    print(f"app_name:{app_name}") 
    secret = secrets.get(app_name)
    if not secret:
        print(f"No OTP secret found for {app_name}")
        return None 
    
     # ---- Decide Echo vs Billing using URL ----
    purpose = await detect_purpose(page)  # "Echo" | "Billing"

    # ---- Explicit secret selection ----
    secret = secret.get(purpose) 
    if not secret:
        print(f"No {purpose} OTP secret for app: {app_name}")
        return None  
    

    # ---- SELECTORS BY SITE (THIS IS THE FIX) ----
    current_url = page.url.lower() 
    print(f"Billing:{current_url}")
    if "sso.ema.md" in current_url:
        otp_input = "#otp"
        submit_btn = "button[name='login']"
        invalid_msg = None
    else:
        otp_input = '//*[@id="MainContent_txtTOTP"]'
        submit_btn = '#MainContent_btnTOTPSubmit'
        invalid_msg = "Invalid Verification Code"

    print(f"check secret by dhamu {secret}")
    
    # ---- Generate OTP ---- 
    totp = pyotp.TOTP(secret)
    print(f"check totp by dhamu {totp}")

    # Sync with the next 30-second window
    time_remaining = totp.interval - (time.time() % totp.interval)

    # If less than 5 seconds left, wait for the next cycle
    if time_remaining < 5:
        print(f"Waiting {int(time_remaining)} seconds for next OTP window...")
        await page.wait_for_timeout(int(time_remaining * 1000))

    # Generate fresh OTP
    otp = totp.now()
    print(f"Generated OTP: {otp}") 
    
     # ---- Enter OTP ----
    await page.wait_for_selector(otp_input, timeout=10000)
    await page.fill(otp_input, "")
    await page.type(otp_input, otp, delay=20)

    await page.click(submit_btn)
    await page.wait_for_timeout(1000)

    # ---- Retry (Billing/Echo only) ----
    if invalid_msg and await page.locator(f"text={invalid_msg}").is_visible():
        print("OTP rejected. Retrying...")

        otp = totp.now()
        await page.fill(otp_input, "")
        await page.type(otp_input, otp, delay=20)
        await page.click(submit_btn)
        await page.wait_for_timeout(1000)

        if await page.locator(f"text={invalid_msg}").is_visible():
            print("OTP failed again.")
            return None

    print("OTP submitted successfully.")
    return otp


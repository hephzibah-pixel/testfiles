import pyotp
import time

totp = pyotp.TOTP('6ZLV3UEZYPUQII32BJA2DWBSYX5DEYKO')

# Generate OTP
otp = totp.now()
print("Generated OTP:", otp)

# Verify immediately
is_valid_now = totp.verify(otp)
print("Is OTP valid now?", is_valid_now)

# Wait for OTP to expire (30 seconds)
time.sleep(30)

# Verify again after expiry
is_valid_later = totp.verify(otp)
print("Is OTP valid after 30 seconds?", is_valid_later)

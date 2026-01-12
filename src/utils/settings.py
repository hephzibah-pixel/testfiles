from pathlib import Path

# Get project root directory
PROJECT_ROOT = Path(__file__).parent.parent.parent

USER_DATA_DIR = "./playwright user data"

base_url = "https://app.onelogin.com/launch/" 

OTP_SECRETS_JSON = PROJECT_ROOT / "src" / "config" / "otp_secrets.json" 


# Report directory for Excel files and PDF downloads
REPORT_DIR = PROJECT_ROOT / "src" / "Echo automation Output"
DOWNLOAD_DIR = REPORT_DIR  # Alias for backward compatibility

# Prefect Concurrency Settings
MAX_CONCURRENT_TASKS = 50  # Limits concurrent document downloads per TIN
MAX_CONCURRENT_PRACTICES = 3  # Limits concurrent practices (each needs own browser)
"""
Playwright fixtures and configuration for tests.
"""
import pytest
from playwright.async_api import async_playwright, Playwright
from pathlib import Path
import sys

# Add project root to path
project_root = Path(__file__).parent.parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))


@pytest.fixture(scope="session")
async def playwright() -> Playwright:
    """Playwright instance fixture."""
    async with async_playwright() as p:
        yield p


@pytest.fixture(scope="session")
async def browser(playwright: Playwright):
    """Browser instance fixture."""
    browser = await playwright.chromium.launch(headless=False)
    yield browser
    await browser.close()


@pytest.fixture
async def page(browser):
    """Page fixture."""
    page = await browser.new_page()
    yield page
    await page.close()


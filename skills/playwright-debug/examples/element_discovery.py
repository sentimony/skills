import sys
from playwright.sync_api import sync_playwright
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

sys.excepthook = lambda *_: print('Discovery failed; details omitted.', file=sys.stderr)

# Example: Discovering buttons and other elements on a page

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    page = browser.new_page()

    # Navigate to page and wait for it to render
    page.goto('http://127.0.0.1:5173', wait_until='domcontentloaded')
    try:
        page.wait_for_function(
            "() => document.body.innerText.trim().length > 0", timeout=5000)
    except PlaywrightTimeoutError:
        pass  # text-free page (canvas/WebGL) - proceed to screenshot recon

    # Discover all buttons on the page
    buttons = page.locator('button').all()
    print(f"Found {len(buttons)} buttons:")

    # Discover links
    links = page.locator('a[href]').all()
    print(f"\nFound {len(links)} links:")

    # Discover input fields
    inputs = page.locator('input, textarea, select').all()
    print(f"\nFound {len(inputs)} input fields:")
    # Element text, attributes, URLs, and screenshots are omitted: page content may
    # contain secrets. Only expose them after reliable local sanitization.

    browser.close()

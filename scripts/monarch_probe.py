import json
from pathlib import Path
from playwright.sync_api import sync_playwright

out = Path("monarch-probe")
out.mkdir(exist_ok=True)
events = []
with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    page = browser.new_page(viewport={"width": 1600, "height": 1100})
    def record(response):
        kind = response.request.resource_type
        if kind in ("image", "xhr", "fetch", "script", "document"):
            events.append({"url": response.url, "status": response.status,
                           "type": kind, "content_type": response.headers.get("content-type", "")})
    page.on("response", record)
    try:
        page.goto("https://dust.aemet.es/products/daily-dust-products", wait_until="domcontentloaded", timeout=90000)
        page.wait_for_timeout(15000)
        for frame in page.frames:
            try:
                button = frame.get_by_role("button", name="OK", exact=True)
                if button.count() and button.first.is_visible():
                    button.first.click(timeout=3000)
            except Exception:
                pass
        page.wait_for_timeout(15000)
        page.screenshot(path=str(out / "page.png"), full_page=True)
        for i, frame in enumerate(page.frames):
            try:
                (out / f"frame-{i}.txt").write_text(frame.locator("body").inner_text(timeout=5000))
            except Exception:
                pass
        print("Frames:", [f.url for f in page.frames])
    finally:
        (out / "network.json").write_text(json.dumps(events, indent=2))
        print(json.dumps(events, indent=2))
        browser.close()

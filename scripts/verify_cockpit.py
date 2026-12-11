"""Browser smoke check. Requires Playwright and a local Chromium executable."""

import asyncio
import os
from pathlib import Path
from urllib.parse import urlsplit

from playwright.async_api import async_playwright, expect

LOCAL_URL = "http://127.0.0.1:8020"
CHROME = os.getenv("OPSPULSE_CHROMIUM_EXECUTABLE", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")


async def verify():
    url = os.getenv("OPSPULSE_COCKPIT_URL", LOCAL_URL)
    target = urlsplit(url)
    if url != LOCAL_URL and (
        target.scheme != "https" or not target.hostname or not target.hostname.endswith(".up.railway.app")
        or target.username or target.password or target.path not in ("", "/")
        or target.query or target.fragment or target.port not in (443, None)
    ):
        raise RuntimeError("Expected the loopback cockpit or a Railway-generated HTTPS origin")
    token_file = os.getenv("OPSPULSE_COCKPIT_TOKEN_FILE")
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True, executable_path=CHROME)
        try:
            print(f"Browser: Chromium {browser.version}", flush=True)
            page = await browser.new_page(viewport={"width": 1280, "height": 900})
            await page.goto(url)
            await expect(page.get_by_role("heading", name="IT operations assistant")).to_be_visible()
            await expect(page.locator("#service-state")).to_have_text("Services ready")
            if token_file:
                if urlsplit(page.url).netloc != target.netloc:
                    raise RuntimeError("Cockpit navigated to a different host")
                prompt = page.get_by_label("Access token")
                await expect(prompt).to_be_visible()
                await prompt.fill(Path(token_file).read_text().strip())
                await prompt.press("Tab")
            await expect(page.locator("#total")).not_to_have_text("—")
            start_total = int((await page.locator("#total").inner_text()).replace(",", ""))
            await expect(page.get_by_label("Force Cache Bypass")).not_to_be_checked()
            await page.get_by_role("button", name="Reset paraphrase").click()
            await expect(page.get_by_label("Message")).to_have_value(
                "Could you explain the company password reset procedure?"
            )

            async def passthrough(route):
                # Delay the actual request enough to observe the loading state in headless Chrome.
                await asyncio.sleep(0.3)
                await route.continue_()

            await page.route("**/api/chat", passthrough)
            async with page.expect_response(lambda response: response.url.endswith("/api/chat")) as pending:
                await page.locator("#send").click()
                await expect(page.locator("#send")).to_have_text("Working…")
            response = await pending.value
            assert response.ok
            result = await response.json()
            assert result["cache_status"] == "HIT" and result["similarity"] >= 0.95
            await expect(page.locator("#badge")).to_have_text("CACHE HIT")
            await expect(page.locator("#similarity")).to_have_text(f'{result["similarity"]:.5f}')
            if await page.locator("#trace-link").get_attribute("href") != result["trace_url"]:
                raise RuntimeError("The cockpit did not show the exact API trace URL")
            await expect(page.locator(".assistant p")).to_have_text(result["response"])
            await expect(page.locator("#waterfall li")).to_have_count(len(result["spans"]))
            await expect(page.locator("#total")).to_have_text(f"{start_total + 1:,}")
            print("PASS: real cache hit, answer, metrics update, loading state, trace link, and span waterfall")

            await page.set_viewport_size({"width": 390, "height": 844})
            assert await page.evaluate("document.documentElement.scrollWidth === innerWidth")
            panels = await page.locator(".workspace .panel").evaluate_all(
                "(panels) => panels.map(panel => panel.getBoundingClientRect().top)"
            )
            assert panels[1] > panels[0]
            print("PASS: responsive single-column cockpit at 390 pixels")

            await page.unroute("**/api/chat", passthrough)

            async def fail(route):
                await route.abort()

            await page.route("**/api/chat", fail)
            await page.get_by_label("Message").fill("Browser network failure fixture")
            await page.locator("#send").click()
            await expect(page.get_by_role("alert")).to_have_text("The service could not be reached. Try again.")
            await expect(page.locator("#send")).to_be_enabled()
            print("PASS: browser error and loading reset, with an intentionally aborted fixture request")

            await page.unroute("**/api/chat", fail)
            unsafe_text = '<img src="/bad" onerror="window.opspulseInjected=true">'

            async def markup_fixture(route):
                await route.fulfill(json={**result, "response": unsafe_text})

            await page.route("**/api/chat", markup_fixture)
            await page.get_by_label("Message").fill("Browser safe text rendering fixture")
            await page.locator("#send").click()
            await expect(page.locator(".assistant p").last).to_have_text(unsafe_text)
            assert await page.locator("#conversation img").count() == 0
            assert await page.evaluate("window.opspulseInjected === undefined")
            print("PASS: inert model markup in a browser-only rendering fixture")
        finally:
            await browser.close()


if __name__ == "__main__":
    asyncio.run(verify())

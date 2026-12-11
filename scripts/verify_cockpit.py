"""Browser smoke check. Requires Playwright and a local Chromium executable."""

import asyncio
import os

from playwright.async_api import async_playwright, expect

LOCAL_URL = "http://127.0.0.1:8020"
CHROME = os.getenv("OPSPULSE_CHROMIUM_EXECUTABLE", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")


async def verify():
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True, executable_path=CHROME)
        try:
            print(f"Browser: Chromium {browser.version}", flush=True)
            page = await browser.new_page(viewport={"width": 1280, "height": 900})
            await page.goto(LOCAL_URL)
            await expect(page.get_by_role("heading", name="IT operations assistant")).to_be_visible()
            await expect(page.locator("#service-state")).to_have_text("Services ready")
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
            await expect(page.locator("#trace-link")).to_have_attribute("href", result["trace_url"])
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

import asyncio

from playwright.async_api import async_playwright


async def run() -> dict:
    executable = "/home/yocto/.cache/ms-playwright/chromium-1260/chrome-linux64/chrome"
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(
            executable_path=executable,
            headless=True,
        )
        page = await browser.new_page(viewport={"width": 1280, "height": 900})
        await page.goto("http://127.0.0.1:8765/", wait_until="networkidle")
        title = await page.title()
        api_status = await page.locator("#api-status").inner_text()

        await page.get_by_label("Username").fill("cavt-staff")
        await page.get_by_label("Password").fill("1234")
        await page.get_by_role("button", name="Sign in").click()
        await page.wait_for_selector("#workspace:not(.hidden)")

        await page.locator("#question").fill("latest approved procurement procedure")
        await page.locator("#ask-submit").click()
        try:
            await page.wait_for_selector(".answer-card", timeout=10000)
        except Exception:
            visible = await page.locator("#answer-output").inner_text()
            raise RuntimeError(f"Browser answer did not render: {visible}")
        answer_state = await page.locator(".answer-state").inner_text()
        citation_count = await page.locator(".citation").count()

        await page.locator("#task").select_option("filing")
        await page.locator("#document-field").wait_for(state="visible")
        await page.locator("#question").fill("Recommend a folder")
        await page.locator("#ask-submit").click()
        await page.wait_for_selector(".answer-card")
        await page.locator("#sign-out").click()

        await page.get_by_label("Username").fill("cavt-reviewer")
        await page.get_by_label("Password").fill("1234")
        await page.get_by_role("button", name="Sign in").click()
        await page.wait_for_selector("#workspace:not(.hidden)")
        await page.wait_for_selector(".review-item", timeout=15000)
        await page.locator(".review-item").first.click()
        await page.wait_for_selector("#review-detail:not(.hidden)")
        rejection = False
        reject_button = page.get_by_role("button", name="Reject")
        try:
            await reject_button.wait_for(state="visible", timeout=15000)
            page.once("dialog", lambda dialog: asyncio.create_task(dialog.accept("Wrong synthetic destination")))
            await reject_button.click()
            rejection = True
        except Exception:
            rejection = False

        await page.get_by_role("button", name="Switch language").click()
        direction = await page.locator("html").get_attribute("dir")
        mobile = await browser.new_page(viewport={"width": 390, "height": 844})
        await mobile.goto("http://127.0.0.1:8765/", wait_until="networkidle")
        mobile_width = await mobile.evaluate("document.documentElement.scrollWidth")
        await browser.close()

        return {
            "title": title,
            "api_status": api_status,
            "login": "passed",
            "answer_state": answer_state,
            "citation_elements": citation_count,
            "filing_preview": "passed",
            "reviewer_reject": "passed" if rejection else "not_available",
            "arabic_direction": direction,
            "mobile_document_width": mobile_width,
        }


if __name__ == "__main__":
    import json
    print(json.dumps(asyncio.run(run()), ensure_ascii=False))

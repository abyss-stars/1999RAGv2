"""Browser acceptance on a local release. Pass query and speaker from local fixtures."""

import argparse

from playwright.sync_api import expect, sync_playwright


def main():
    p = argparse.ArgumentParser()
    p.add_argument("query")
    p.add_argument("speaker")
    p.add_argument("--port", type=int, default=8790)
    args = p.parse_args()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="msedge", headless=True)
        for width in (1366, 390):
            page = browser.new_page(viewport={"width": width, "height": 850})
            page.set_default_timeout(15000)
            errors = []
            page.on("pageerror", lambda exc, errors=errors: errors.append(str(exc)))
            page.goto(f"http://127.0.0.1:{args.port}/#library")
            page.locator("#explore-keywords").fill(args.query)
            page.locator("#explore-keywords").press("Enter")
            hit = page.locator(".lib-hit").first
            expect(hit.locator("mark").first).to_have_text(args.query, timeout=15000)
            hit.locator(".lib-hit-actions button").first.click()
            expect(page.locator(".lib-line-target")).to_contain_text(args.query, timeout=15000)
            page.get_by_label("章内搜索", exact=True).fill(args.query)
            page.locator(".lib-reader-body mark").first.wait_for()
            for tab in ["read", "people", "coverage", "explore"]:
                page.locator("#lib-tab-" + tab).click()
                if tab == "people":
                    field = page.get_by_label("人物姓名或别名")
                    field.fill(args.speaker)
                    field.press("Enter")
                    page.locator("#lib-panel-people").get_by_text(
                        args.speaker, exact=True
                    ).first.wait_for()
                assert page.evaluate("document.documentElement.scrollWidth") <= width, (width, tab)
            page.locator('a[href="#archive"]').first.click()
            page.get_by_label("搜索原文").fill(args.query)
            page.get_by_label("搜索原文").press("Enter")
            page.locator("mark").first.wait_for()
            assert not errors, errors
            print(width, "PASS")
            page.close()
        browser.close()


if __name__ == "__main__":
    main()

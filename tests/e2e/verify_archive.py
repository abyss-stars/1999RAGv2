"""Offline acceptance against a running pilot. No game text is bundled."""

import argparse
import csv
import io
import json
import re
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen

from playwright.sync_api import expect, sync_playwright


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--port", type=int, default=8790)
    p.add_argument("--source", type=Path, help="optional, locked mainline directory")
    args = p.parse_args()
    base = f"http://127.0.0.1:{args.port}"

    def get(path, **params):
        with urlopen(base + "/api/" + path + "?" + urlencode(params), timeout=10) as response:
            return response.read()

    def search(**params):
        return json.loads(get("search", **params))

    q = "灯"
    selected = "demo"
    line = 1
    if args.source:
        selected = "101"
        line = 46
        lines = {
            key: next(args.source.glob(key + "-*.md")).read_text("utf8").splitlines()
            for key in ("101", "313")
        }
        speaker, q = lines["101"][45].split("**：", 1)
        q = q[:-1]
        # Independent oracle: source positions, no imports from the application.
        for literal in [q, speaker[2:], "的", "……"]:
            expected = []
            for key, chapter in lines.items():
                for n, raw in enumerate(chapter, 1):
                    spoken = re.fullmatch(r"(?:\s*- )?\*\*([^*]+)\*\*：(.*)", raw)
                    if not spoken:
                        continue
                    body = spoken[2].replace("<br>", "\n")
                    for offset in range(len(body)):
                        if body[offset:].startswith(literal):
                            expected.append((key, n, offset))
            params = {"q": literal, "kinds": "dialogue", "limit": 73}
            result = search(**params)
            actual = []
            while True:
                actual.extend(
                    (h["record"]["document"], h["record"]["entry"]["line"], h["start"])
                    for h in result["hits"]
                )
                if not result["cursor"]:
                    break
                result = search(**params, cursor=result["cursor"])
            assert expected and actual == expected
            data = get("export", fmt="csv", release=result["release"], **params)
            exported = [
                (r["document"], int(r["line"]), int(r["start_cp"]))
                for r in csv.DictReader(io.StringIO(data.decode("utf-8-sig")))
            ]
            assert exported == actual
            print("dialogue oracle / API / CSV:", len(actual))
        h = search(q=q)["hits"][0]
        row = h["record"]["entry"]
        assert (row["line"], row["unit"], row["section"], row["speaker"]) == (
            46,
            "10101",
            "script 100010",
            speaker[2:],
        )
        q313 = lines["313"][29]
        assert search(q=q313)["hits"][0]["record"]["document"] == "313"
        for name in ("versions", "through"):
            result = search(q=q313, **{name: "4.0"})
            assert not result["hits"] and result["excluded"]["inferred"] > 0
        for n, other in [(262, 272), (272, 262)]:
            hit = search(q=lines["101"][n - 1].split("**：")[1])["hits"][0]
            r = hit["record"]
            ctx = json.loads(
                get(
                    "evidence/" + r["atom"],
                    revision=r["revision"],
                    start=hit["start"],
                    end=hit["end"],
                    through="1.0",
                    full="true",
                )
            )
            positions = {i["entry"]["line"] for i in ctx["rows"]}
            assert n in positions and other not in positions
            assert all(i["document"] == "101" for i in ctx["rows"])
        print("version, speaker, location and branch checks passed")
    hit = search(q=q, categories="mainline" if args.source else "profile")["hits"][0]
    assert hit["record"]["document"] == selected
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="msedge", headless=True)
        for width in (1280, 375):
            page = browser.new_page(viewport={"width": width, "height": 810})
            page.set_default_timeout(6000)
            page.goto(base + "/#archive")
            page.locator("article").first.wait_for()
            page.get_by_label("资料分类").select_option("mainline" if args.source else "profile")
            page.get_by_label("搜索原文").fill(q)
            page.get_by_role("button", name="检索", exact=True).click()
            expect(page.locator(".summary")).to_contain_text("分类 ")
            card = page.locator("article").first
            expect(card.locator("mark")).to_have_text(q)
            expect(card).to_contain_text("L" + str(line))
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
            card.get_by_role("button").click()
            expect(page.locator("dialog .focus mark")).to_have_text(q)
            page.get_by_text("跳转原文").click()
            page.get_by_text("返回前后文").wait_for()
            expect(page.locator("dialog .focus")).to_contain_text("L" + str(line))
            page.keyboard.press("Escape")
            for name in ["导出 CSV", "Markdown"]:
                with page.expect_download() as download:
                    page.get_by_text(name).click()
                content = download.value.path().read_text("utf-8-sig")
                assert hit["record"]["atom"] in content and q in content
            page.close()
            print("browser PASS", width)
        browser.close()


if __name__ == "__main__":
    main()

"""Optional UI test: pip install playwright; playwright install chromium; python -m tests.browser_smoke."""
import os
import tempfile
import threading
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from radar import DEFAULTS, Radar, serve
from tests.test_radar import NOW, RECENT, rss

def main():
    with tempfile.TemporaryDirectory() as tmp:
        def fixture(u):
            if "bad" in u: raise ValueError("模拟离线")
            return rss(("Launch: open model","https://example.org/demo",RECENT)),u
        r=Radar(Path(tmp)/"browser.sqlite3",fixture,lambda:NOW)
        r.save(dict(DEFAULTS,sources=[{"name":"UI 测试源","url":"https://example.org/good"}]))
        server=serve(r,0)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        try:
            with sync_playwright() as p:
                executable=os.environ.get("RADAR_TEST_CHROMIUM")
                options={"executable_path":executable} if executable else {}
                b=p.chromium.launch(**options)
                page=b.new_page(viewport={"width":1100,"height":800})
                errors=[]
                page.on("pageerror",lambda err:errors.append(str(err)))
                page.goto(f"http://127.0.0.1:{server.server_port}")
                expect(page.get_by_role("heading",name="AI 资讯雷达")).to_be_visible()
                expect(page.locator("#matches")).to_have_text("0")
                page.get_by_role("button",name="立即扫描").click()
                expect(page.locator("#top")).to_contain_text("Launch: open model")
                expect(page.locator("#fresh")).to_have_text("1")
                page.get_by_role("button",name="立即扫描").click()
                expect(page.locator("#fresh")).to_have_text("0")
                page.locator("#settings summary").click()
                page.locator("#sources").fill("UI 测试源 | https://example.org/good\n离线源 | https://example.org/bad")
                page.locator("#exclude").fill("launch")
                page.get_by_role("button",name="保存设置").click()
                expect(page.locator("#matches")).to_have_text("0")
                page.get_by_role("button",name="立即扫描").click()
                expect(page.locator("#source-status")).to_contain_text("扫描失败")
                expect(page.locator("#top")).to_contain_text("最近 24 小时没有符合条件")
                page.set_viewport_size({"width":390,"height":850})
                assert page.evaluate("document.documentElement.scrollWidth<=window.innerWidth"),"mobile overflow"
                assert not errors, errors
                b.close()
                print("Chromium smoke: launch / scan / rescan / config / offline source / mobile layout PASS")
        finally:
            server.shutdown(); server.server_close()

if __name__=="__main__":main()

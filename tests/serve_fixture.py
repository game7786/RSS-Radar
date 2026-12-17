"""Test-only HTTP backend. Never exposed beyond loopback."""
import tempfile
from pathlib import Path
from radar import DEFAULTS,Radar,serve
from tests.test_radar import NOW,RECENT,rss

def fixture(u):
    if "bad" in u: raise ValueError("模拟离线")
    return rss(("Launch: open model","https://example.org/demo",RECENT)),u

with tempfile.TemporaryDirectory() as d:
    r=Radar(Path(d)/"dom.sqlite3",fixture,lambda:NOW)
    r.save(dict(DEFAULTS,sources=[{"name":"UI 测试源","url":"https://example.org/good"}]))
    with serve(r,0) as s:
        print(f"http://127.0.0.1:{s.server_port}",flush=True)
        s.serve_forever()

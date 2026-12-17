import json
import tempfile
import threading
import unittest
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from xml.sax.saxutils import escape

from radar import DEFAULTS, Radar, canonical, check_public, parse_feed, serve, timestamp, validated

NOW = int(datetime(2026,12,17,10,tzinfo=timezone.utc).timestamp())
A = "https://alpha.example.org/rss"
B = "https://beta.example.org/rss"

def rss(*entries):
    return ("<rss version='2.0'><channel>"+ "".join(
        f"<item><title>{escape(title)}</title><link>{escape(link)}</link>"
        +(f"<pubDate>{date}</pubDate>" if date else "")+"</item>"
        for title,link,date in entries)+"</channel></rss>").encode()

RECENT = "Thu, 17 Dec 2026 09:30:00 GMT"
AT_LIMIT = "Wed, 16 Dec 2026 10:00:00 GMT"
OLD = "Wed, 16 Dec 2026 09:59:59 GMT"
FUTURE = "Thu, 17 Dec 2026 10:00:01 GMT"

class CoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/"test.sqlite3"
        self.feed={
            A:rss(("Open source model","https://example.org/story?utm_source=rss",RECENT),("Old","https://example.org/old",OLD),("No date","https://example.org/notime",""),("Scheduled","https://example.org/future",FUTURE)),
            B:rss(("Open source model","https://example.org/story/#top",RECENT),("Launch","https://example.org/launch",AT_LIMIT)),
        }
        self.now=NOW
        self.r=Radar(self.path,self.fetch,lambda:self.now)
        self.config=dict(DEFAULTS,sources=[{"name":"A","url":A},{"name":"B","url":B}])
        self.r.save(self.config)
    def fetch(self,u):
        if isinstance(self.feed[u],Exception):raise self.feed[u]
        return self.feed[u],u
    def test_clean_window_and_cross_source_dedupe(self):
        d=self.r.scan()
        self.assertEqual(d["last_scan"]["new_recent"],2)
        self.assertEqual(d["matches"],2)
        self.assertEqual(d["items"][0]["sources"],["A","B"])
        self.assertEqual(d["sources"][0]["unknown_date"],1)
        self.assertNotIn("scheduled",json.dumps(d).lower())
    def test_unchanged_second_run(self):
        self.r.scan()
        self.assertEqual(self.r.scan()["last_scan"]["new_recent"],0)
    def test_one_new_article_next_scan(self):
        self.r.scan()
        self.feed[B]=rss(("Another release","https://example.org/new",RECENT))
        d=self.r.scan()
        self.assertEqual(d["last_scan"]["new_recent"],1)
        self.assertEqual(d["matches"],3)
    def test_word_filter_priority_and_immediate_update(self):
        self.r.scan()
        self.r.save(dict(self.config,include="model,Launch",exclude="launch",priority="source"))
        d=self.r.state()
        self.assertEqual(d["matches"],1)
        self.assertEqual(d["items"][0]["matches"],["source"])
    def test_failure_preserves_other_feed_and_cache(self):
        self.r.scan()
        self.feed[A]=ValueError("offline")
        self.feed[B]=rss(("Fresh","https://example.org/fresh",RECENT))
        d=self.r.scan()
        self.assertEqual([s["status"] for s in d["sources"]],["error","ok"])
        self.assertEqual(d["last_scan"]["new_recent"],1)
        self.assertEqual(d["matches"],3)
    def test_old_results_expire_and_config_persists(self):
        self.r.scan()
        self.now += 86401
        reopened=Radar(self.path,self.fetch,lambda:self.now)
        self.assertEqual(reopened.config()["sources"],self.config["sources"])
        self.assertEqual(reopened.state()["matches"],0)
    def test_empty_and_busy(self):
        self.assertIsNone(self.r.state()["last_scan"])
        self.r.lock.acquire()
        try:self.assertIsNone(self.r.scan())
        finally:self.r.lock.release()
    def test_removed_source_drops_out(self):
        self.r.scan();self.r.save(dict(self.config,sources=self.config["sources"][:1]))
        self.assertEqual(self.r.state()["matches"],1)
    def test_atom_and_relative_url(self):
        atom=b"""<feed xmlns="http://www.w3.org/2005/Atom">
          <entry><title> New  tool </title><link rel="self" href="/feed"/><link href="/post"/><published>2026-12-17T09:30:00Z</published></entry>
          <entry><title>Update without published date</title><link href="/post2"/><updated>2026-12-17T09:30:00Z</updated></entry></feed>"""
        n,items=parse_feed(atom,A)
        self.assertEqual(n,2);self.assertEqual(items[0]["link"],"https://alpha.example.org/post")
        self.assertEqual(items[0]["title"],"New tool")
        self.assertIsNone(items[1]["published"])
    def test_date_and_url_normalization(self):
        self.assertEqual(timestamp("2026-12-17T18:00:00+08:00"),NOW)
        self.assertIsNone(timestamp("2026-12-17"))
        self.assertEqual(canonical("https://example.org/a/?id=7&utm_x=5#end"),"https://example.org/a?id=7")
        self.assertNotEqual(canonical("https://example.org/a?id=7"),canonical("https://example.org/a?id=8"))
    def test_invalid_sources(self):
        for s in ("https://127.0.0.1/feed","https://[::1]/rss","https://test.local/","http://example.org/","https://user@example.org/","https://example.org:81/"):
            with self.subTest(s=s):
                with self.assertRaises(ValueError):check_public(s)
        with self.assertRaises(ValueError):validated(dict(self.config,minutes=0))
        with self.assertRaises(ValueError):validated(dict(self.config,sources=self.config["sources"]*2))
    def test_malformed_and_nonfeed_xml(self):
        for x in (b"<html/>",b"<!DOCTYPE rss><rss/>",b"<rss>"):
            with self.assertRaises((ValueError, ET.ParseError)) as caught:parse_feed(x,A)
            self.assertTrue(str(caught.exception))
    def test_http_through_app_routes(self):
        srv=serve(self.r,0)
        worker=threading.Thread(target=srv.serve_forever,daemon=True);worker.start()
        try:
            base=f"http://127.0.0.1:{srv.server_port}"
            with urlopen(base,timeout=3) as p:
                self.assertIn("AI 资讯雷达",p.read().decode())
                self.assertIn("script-src 'self'",p.headers["Content-Security-Policy"])
            for path in ("/app.js","/style.css","/api/state"):
                with urlopen(base+path,timeout=3) as p:self.assertTrue(p.read())
            def post(path,body,origin=None):
                h={"Content-Type":"application/json"}
                if origin:h["Origin"]=origin
                with urlopen(Request(base+path,data=json.dumps(body).encode(),headers=h),timeout=3) as p:
                    return json.load(p)
            self.assertEqual(post("/api/scan",{},base)["matches"],2)
            self.assertEqual(post("/api/config",dict(self.config,exclude="launch"),base)["exclude"],"launch")
            with self.assertRaises(HTTPError) as e:post("/api/scan",{},"https://elsewhere.example")
            self.assertEqual(e.exception.code,403)
            with urlopen(base+"/api/state",timeout=3) as p:self.assertEqual(json.load(p)["matches"],1)
        finally:
            srv.shutdown();srv.server_close();worker.join(timeout=3)

if __name__=="__main__":unittest.main()

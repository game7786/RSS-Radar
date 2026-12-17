"""RSS Radar: local RSS/Atom shortlist, Python standard library only."""
import argparse
import concurrent.futures
import email.utils
import html
import ipaddress
import json
import re
import socket
import sqlite3
import sys
import threading
import urllib.parse as url
import urllib.request
import webbrowser
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

VERSION = "0.2.0"
ROOT = Path(__file__).resolve().parent
DEFAULTS = {
    "sources": [
        {"name": "OpenAI News", "url": "https://openai.com/news/rss.xml"},
        {"name": "Google Innovation & AI", "url": "https://blog.google/innovation-and-ai/rss/"},
    ],
    "include": "", "exclude": "", "priority": "release,launch,open source,model,Gemini,Codex,开源,发布", "minutes": 60,
}
UA = "RSSRadar/0.2 (+https://github.com/game7786/RSS-Radar)"
MAX_FEED = 2_000_000

def now_ts():
    return int(datetime.now(timezone.utc).timestamp())

def timestamp(value):
    for parse in (lambda x: datetime.fromisoformat(x.replace("Z", "+00:00")), email.utils.parsedate_to_datetime):
        try:
            dt = parse(value.strip())
            if dt and dt.tzinfo is not None:
                return int(dt.timestamp())
        except (ValueError, TypeError, OverflowError, AttributeError, OSError):
            pass
    return None

def clean(value):
    return " ".join(html.unescape(re.sub(r"<[^>]*>", " ", value or "")).split())

def safe_url(s, *, source=False):
    try:
        p = url.urlsplit(s)
        if (p.scheme not in ({"https"} if source else {"http", "https"}) or not p.hostname
                or p.username is not None or p.password is not None
                or (source and p.port not in (None, 443))
                or any(c.isspace() or ord(c) < 32 for c in s) or "\\" in s):
            raise ValueError()
        return p
    except (TypeError, ValueError):
        raise ValueError("请填写不含账号或空格的公开 HTTPS 订阅地址" if source else "无效文章链接") from None

def canonical(s):
    p = safe_url(s)
    kept = [(k,v) for k,v in url.parse_qsl(p.query, keep_blank_values=True)
            if not k.lower().startswith("utm_") and k.lower() not in {"fbclid","gclid","igshid","mc_cid","mc_eid"}]
    return url.urlunsplit((p.scheme.lower(), p.netloc.lower(), p.path.rstrip("/") or "/", url.urlencode(sorted(kept)), ""))

def field(node, *names):
    for n in names:
        child = node.find("{*}" + n)
        if child is not None:
            value = "".join(child.itertext()).strip()
            if value:
                return value
    return ""

def parse_feed(raw, base):
    # RSS/Atom don't need a DTD; reject it before handing XML to the parser.
    xml_ascii = raw.replace(bytes([0]), b"")
    if re.search(br"<!\s*(?:DOCTYPE|ENTITY)\b", xml_ascii, re.I):
        raise ValueError("拒绝含 DTD 或实体的订阅")
    root = ET.fromstring(raw)
    kind = root.tag.rsplit("}", 1)[-1].lower()
    if kind not in {"rss", "rdf", "feed"}:
        raise ValueError("来源没有返回 RSS/Atom XML")
    nodes = root.findall(".//{*}item") if kind != "feed" else root.findall("{*}entry")
    out = []
    for e in nodes:
        title = clean(field(e, "title"))[:300]
        link = next((l.get("href") or l.text for l in e.findall("{*}link")
                     if l.get("rel","alternate") == "alternate" and (l.get("href") or l.text)), "")
        date = timestamp(field(e, "published", "pubDate", "date", "issued"))
        if not title or not link:
            continue
        link = url.urljoin(base, link.strip())
        try:
            key = canonical(link)
        except ValueError:
            continue
        if len(link) > 3000:
            continue
        out.append({"key":key,"title":title,"link":link,"published":date,
                    "summary":clean(field(e,"description","summary","content","encoded"))[:700]})
    return len(nodes), out

def check_public(s):
    p = safe_url(s, source=True)
    host = p.hostname.rstrip(".")
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        literal = None
    if literal is not None and not literal.is_global:
        raise ValueError("订阅需使用公开网络地址")
    if literal is None and (not re.fullmatch(r"(?:[a-z0-9-]+\.)+[a-z](?:[a-z0-9-]*[a-z0-9])?", host, re.I)
                            or host.endswith((".local", ".localhost", ".internal", ".home", ".lan"))):
        raise ValueError("订阅需使用公开域名")
    # A host-configured HTTPS proxy can own DNS resolution and access policy.
    if not (urllib.request.getproxies().get("https") and not urllib.request.proxy_bypass(p.hostname)):
        infos = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
        if not infos or any(not ipaddress.ip_address(a[4][0].split("%",1)[0]).is_global for a in infos):
            raise ValueError("订阅需使用公开网络地址")
    return p

class CheckedRedirect(urllib.request.HTTPRedirectHandler):
    max_redirections = 4
    max_repeats = 2
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check_public(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)

def fetch(s):
    check_public(s)
    opener = urllib.request.build_opener(CheckedRedirect())
    req = urllib.request.Request(s, headers={"User-Agent":UA,"Accept":"application/rss+xml,application/atom+xml,application/xml,text/xml;q=.9,*/*;q=.1","Accept-Encoding":"identity"})
    with opener.open(req, timeout=12) as res:
        raw = res.read(MAX_FEED + 1)
        if len(raw) > MAX_FEED:
            raise ValueError("订阅超过 2 MB")
        return raw, res.geturl()

def terms(s):
    return list(dict.fromkeys(x.strip().casefold() for x in re.split(r"[,，\n]",s) if x.strip()))

def validated(body):
    if not isinstance(body,dict) or not isinstance(body.get("sources"),list) or not 1 <= len(body["sources"]) <= 8:
        raise ValueError("请保留 1 至 8 个订阅源")
    sources, already = [], set()
    for item in body["sources"]:
        if not isinstance(item,dict) or not isinstance(item.get("url"),str) or not isinstance(item.get("name"),str):
            raise ValueError("订阅格式：名称 | HTTPS 地址")
        name, address = item["name"].strip(), item["url"].strip()
        safe_url(address,source=True)
        if not 1 <= len(name) <= 60 or len(address)>1500 or address in already:
            raise ValueError("订阅名称为空、过长或地址重复")
        already.add(address); sources.append({"name":name,"url":address})
    minutes = body.get("minutes")
    if type(minutes) is not int or not 15 <= minutes <= 1440:
        raise ValueError("自动扫描间隔须为 15–1440 分钟")
    out = {"sources":sources,"minutes":minutes}
    for key in ("include","exclude","priority"):
        s = body.get(key,"")
        if not isinstance(s,str) or len(s)>500:
            raise ValueError("关键词长度限 500 字")
        out[key]=s
    return out

class Radar:
    def __init__(self, path, fetcher=fetch, clock=now_ts):
        self.path, self.fetcher, self.clock = path, fetcher, clock
        self.lock = threading.Lock()
        with self.db() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS preferences (id INTEGER PRIMARY KEY CHECK (id=1), data TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS stories (feed TEXT, key TEXT, payload TEXT, published INTEGER, PRIMARY KEY(feed,key));
                CREATE INDEX IF NOT EXISTS stories_published ON stories(published);
                CREATE TABLE IF NOT EXISTS fetch_state (feed TEXT PRIMARY KEY, payload TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS runs (id INTEGER PRIMARY KEY CHECK(id=1), stamp INTEGER NOT NULL, added INTEGER NOT NULL);
            """)
            db.execute("INSERT OR IGNORE INTO preferences VALUES(1,?)",(json.dumps(DEFAULTS),))
    def db(self):
        return sqlite3.connect(self.path, timeout=10)
    def config(self):
        with self.db() as db:
            return json.loads(db.execute("SELECT data FROM preferences WHERE id=1").fetchone()[0])
    def save(self, body):
        cfg = validated(body)
        with self.db() as db:
            db.execute("UPDATE preferences SET data=? WHERE id=1",(json.dumps(cfg,ensure_ascii=False),))
        return cfg
    def results(self, cfg, now, db):
        source_name = {s["url"]:s["name"] for s in cfg["sources"]}
        merged = {}
        includes,excludes,priorities = (terms(cfg[k]) for k in ("include","exclude","priority"))
        query = "SELECT feed,key,payload FROM stories WHERE published BETWEEN ? AND ? ORDER BY published DESC,feed,key"
        for feed,key,payload in db.execute(query,(now-86400,now)):
            if feed not in source_name: continue
            item = json.loads(payload)
            hay = (item["title"]+" "+item["summary"]).casefold()
            if (includes and not any(w in hay for w in includes)) or any(w in hay for w in excludes):
                continue
            matches = [w for w in priorities if w in hay][:12]
            if key in merged:
                names = merged[key]["sources"]
                if source_name[feed] not in names: names.append(source_name[feed])
                continue
            item.update(sources=[source_name[feed]],matches=matches)
            merged[key] = item
        order = sorted(merged.values(),key=lambda i:(-len(i["matches"]),-i["published"],i["key"]))
        return order
    def state(self):
        cfg, stamp = self.config(), self.clock()
        with self.db() as db:
            statuses = dict(db.execute("SELECT feed,payload FROM fetch_state"))
            run = db.execute("SELECT stamp,added FROM runs WHERE id=1").fetchone()
            matches = self.results(cfg,stamp,db)
        return {"version":VERSION,"config":cfg,"now":stamp,"matches":len(matches),"items":matches[:100],"latest":sorted(matches,key=lambda i:(-i["published"],i["key"]))[:100],
                "last_scan":dict(zip(("at","new_recent"),run)) if run else None,
                "sources":[dict(s,**(json.loads(statuses[s["url"]]) if s["url"] in statuses else {"status":"idle"})) for s in cfg["sources"]]}
    def fetch_one(self, s, stamp):
        try:
            raw, base = self.fetcher(s["url"])
            count, entries = parse_feed(raw,base)
            fresh = [x for x in entries if x["published"] is not None and stamp-86400 <= x["published"] <= stamp]
            recent = {item["key"]:item for item in reversed(fresh)}
            return s, recent, {"status":"ok","at":stamp,"entries":count,"recent":len(recent),
                    "unknown_date":sum(x["published"] is None for x in entries)}
        except Exception as e:
            # One bad feed must not discard good feeds or last good records.
            return s, {}, {"status":"error","at":stamp,"error":str(e)[:200] or type(e).__name__}
    def scan(self):
        if not self.lock.acquire(False):
            return None
        try:
            cfg, stamp = self.config(), self.clock()
            with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
                jobs = list(pool.map(lambda s:self.fetch_one(s,stamp),cfg["sources"]))
            enabled = [s["url"] for s in cfg["sources"]]
            placeholders = ",".join("?" for _ in enabled)
            with self.db() as db:
                db.execute("DELETE FROM stories WHERE published < ?",(stamp-7*86400,))
                old = {x[0] for x in db.execute(
                    "SELECT key FROM stories WHERE published BETWEEN ? AND ? AND feed IN ("+placeholders+")",
                    (stamp-86400,stamp,*enabled))}
                observed = set()
                for s,items,report in jobs:
                    feed=s["url"]
                    db.execute("INSERT OR REPLACE INTO fetch_state VALUES(?,?)",(feed,json.dumps(report,ensure_ascii=False)))
                    for key,item in items.items():
                        db.execute("INSERT OR REPLACE INTO stories VALUES(?,?,?,?)",(feed,key,json.dumps(item,ensure_ascii=False),item["published"]))
                        observed.add(key)
                db.execute("INSERT OR REPLACE INTO runs VALUES(1,?,?)",(stamp,len(observed-old)))
            return self.state()
        finally:
            self.lock.release()
    def loop(self, stop):
        while not stop.wait(5):
            cfg=self.config()
            with self.db() as db:
                stamp=db.execute("SELECT stamp FROM runs WHERE id=1").fetchone()
            if not stamp or self.clock()-stamp[0]>=cfg["minutes"]*60:
                self.scan()

def serve(radar, port):
    class Handler(BaseHTTPRequestHandler):
        def reply(self, obj, code=200, mime="application/json; charset=utf-8"):
            raw=obj if isinstance(obj,bytes) else json.dumps(obj,ensure_ascii=False).encode()
            self.send_response(code)
            self.send_header("Content-Type",mime)
            self.send_header("Cache-Control","no-store")
            self.send_header("X-Content-Type-Options","nosniff")
            self.send_header("Content-Security-Policy","default-src 'self'; script-src 'self'; style-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'")
            self.send_header("Content-Length",str(len(raw)))
            self.end_headers(); self.wfile.write(raw)
        def is_local(self):
            return self.headers.get("Host") in {f"127.0.0.1:{self.server.server_port}",f"localhost:{self.server.server_port}"}
        def do_GET(self):
            if not self.is_local(): return self.reply({"error":"仅限本机"},403)
            routes={"/":("index.html","text/html; charset=utf-8"),"/app.js":("app.js","text/javascript; charset=utf-8"),"/style.css":("style.css","text/css; charset=utf-8")}
            if self.path=="/api/state": return self.reply(radar.state())
            if self.path in routes:
                file,mime=routes[self.path]; return self.reply((ROOT/file).read_bytes(),mime=mime)
            self.reply({"error":"未找到"},404)
        def do_POST(self):
            if (not self.is_local() or self.headers.get("Origin") not in (None,"http://"+self.headers.get("Host",""))
                    or self.headers.get("Sec-Fetch-Site") not in (None,"same-origin","none")
                    or self.headers.get("Content-Type","").split(";")[0].strip()!="application/json"):
                return self.reply({"error":"只接受本机网页请求"},403)
            if self.path not in ("/api/config","/api/scan"):return self.reply({"error":"未找到"},404)
            try:
                length=int(self.headers.get("Content-Length","0"))
                if not 0 <= length <= 16000: raise ValueError("请求过大")
                body=json.loads(self.rfile.read(length))
                if self.path=="/api/config":return self.reply(radar.save(body))
                result=radar.scan()
                return self.reply(result if result is not None else {"error":"另一轮扫描正在运行"},200 if result is not None else 409)
            except (ValueError,TypeError) as e:
                return self.reply({"error":str(e)},400)
        def log_message(self,fmt,*args): pass
    return ThreadingHTTPServer(("127.0.0.1",port),Handler)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port",type=int,default=8765)
    parser.add_argument("--open",action="store_true",help="启动后在默认浏览器打开本地页面")
    parser.add_argument("--db",type=Path,default=ROOT/"data"/"radar-v020.sqlite3")
    parser.add_argument("--once",action="store_true",help="扫描一轮并输出 JSON，不启动网页")
    args=parser.parse_args()
    args.db.parent.mkdir(parents=True,exist_ok=True)
    radar=Radar(args.db)
    if args.once:
        result=radar.scan()
        # Always emit UTF-8, including when Windows PowerShell pipes stdout.
        sys.stdout.buffer.write((json.dumps(result,ensure_ascii=False,indent=2)+"\n").encode("utf-8"))
        return 0 if any(s["status"]=="ok" for s in result["sources"]) else 1
    with serve(radar,args.port) as server:
        stop=threading.Event()
        worker=threading.Thread(target=radar.loop,args=(stop,),daemon=True)
        worker.start()
        address=f"http://127.0.0.1:{server.server_port}"
        print(f"RSS Radar {VERSION}: {address}",flush=True)
        if args.open:
            threading.Thread(target=webbrowser.open,args=(address,),daemon=True).start()
        try: server.serve_forever()
        except KeyboardInterrupt: pass
        finally: stop.set()
    return 0

if __name__=="__main__": raise SystemExit(main())

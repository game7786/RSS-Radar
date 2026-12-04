import sqlite3, threading, time, json, urllib.request, urllib.parse, xml.etree.ElementTree as ET, html, re, os
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path
DB=Path(os.environ.get('RADAR_DB',str(Path(__file__).with_name('radar.db')))); LOCK=threading.Lock(); SCAN=threading.Lock()
def db():
 c=sqlite3.connect(DB); c.row_factory=sqlite3.Row; return c
def init():
 with db() as c: c.executescript('CREATE TABLE IF NOT EXISTS config(id INTEGER PRIMARY KEY,url TEXT,words TEXT,minutes INTEGER,last TEXT); INSERT OR IGNORE INTO config VALUES(1,"https://hnrss.org/frontpage","AI,Python",15,""); CREATE TABLE IF NOT EXISTS items(url TEXT,guid TEXT,title TEXT,link TEXT,found TEXT,PRIMARY KEY(url,guid));')
def config():
 with db() as c:return dict(c.execute('SELECT * FROM config').fetchone())
def scan():
 if not SCAN.acquire(False): return {'error':'正在检测'}
 try:
  s=config(); req=urllib.request.Request(s['url'],headers={'User-Agent':'RSSRadar/1.0'});
  with urllib.request.urlopen(req,timeout=15) as r: raw=r.read(2000001)
  if len(raw)>2000000: raise ValueError('RSS 超过 2MB')
  root=ET.fromstring(raw); entries=root.findall('.//item') or root.findall('{*}entry'); words=[w.strip().casefold() for w in s['words'].replace('，',',').split(',') if w.strip()]; n=0; now=time.strftime('%Y-%m-%d %H:%M:%S')
  with db() as c:
   for e in entries:
    title=e.findtext('{*}title',''); desc=e.findtext('{*}description','')+' '+e.findtext('{*}summary',''); l=e.find('{*}link'); link=(l.get('href') or l.text or '') if l is not None else ''; guid=e.findtext('{*}guid') or e.findtext('{*}id') or link or title
    if title and (not words or any(w in (title+' '+desc).casefold() for w in words)):
     n+=c.execute('INSERT OR IGNORE INTO items VALUES(?,?,?,?,?)',(s['url'],guid,title,link,now)).rowcount
   c.execute('UPDATE config SET last=? WHERE id=1',(now+' | 新增 '+str(n)+' 条',))
  return {'new':n,'entries':len(entries)}
 except Exception as e:
  with db() as c:c.execute('UPDATE config SET last=? WHERE id=1',('检测失败：'+str(e),))
  return {'error':str(e)}
 finally: SCAN.release()
def loop():
 last=time.monotonic()
 while True:
  time.sleep(1)
  if time.monotonic()-last>=config()['minutes']*60:
   scan(); last=time.monotonic()
class Handler(BaseHTTPRequestHandler):
 def send(self,obj,code=200):
  b=json.dumps(obj,ensure_ascii=False).encode(); self.send_response(code); self.send_header('Content-Type','application/json; charset=utf-8'); self.end_headers(); self.wfile.write(b)
 def do_GET(self):
  if self.path=='/':
   b=Path(__file__).with_name('index.html').read_bytes(); self.send_response(200); self.send_header('Content-Type','text/html; charset=utf-8'); self.end_headers(); self.wfile.write(b)
  elif self.path=='/state':
   with db() as c: self.send({'config':config(),'items':[dict(x) for x in c.execute('SELECT * FROM items ORDER BY rowid DESC LIMIT 500')]})
  else:self.send({},404)
 def do_POST(self):
  if self.headers.get('Origin') not in (None,'http://127.0.0.1:8765'):return self.send({'error':'不允许跨站请求'},403)
  if self.path=='/scan':return self.send(scan())
  if self.path!='/config':return self.send({},404)
  try:
   d=json.loads(self.rfile.read(min(int(self.headers['Content-Length']),10000))); u=d['url'].strip(); m=int(d['minutes']); w=d['words']; p=urllib.parse.urlsplit(u)
   if p.scheme not in ('http','https') or not p.hostname or p.username or not 1<=m<=1440:raise ValueError('请输入 HTTP(S) RSS 地址和 1–1440 分钟间隔')
   with db() as c:c.execute('UPDATE config SET url=?,words=?,minutes=? WHERE id=1',(u,w,m))
   self.send({'ok':True})
  except Exception as e:self.send({'error':str(e)},400)
if __name__=='__main__':
 init(); threading.Thread(target=loop,daemon=True).start(); print('打开 http://127.0.0.1:8765'); ThreadingHTTPServer(('127.0.0.1',8765),Handler).serve_forever()

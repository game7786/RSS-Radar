import os,tempfile,threading,unittest
from http.server import HTTPServer,BaseHTTPRequestHandler
from pathlib import Path
os.environ['RADAR_DB']=str(Path(tempfile.mkdtemp())/'test.db')
import radar
class Feed(BaseHTTPRequestHandler):
 entries=[('1','AI model update'),('2','Sports news')]
 def do_GET(self):
  b=('<rss><channel>'+''.join(f'<item><guid>{i}</guid><title>{t}</title><link>https://example.com/{i}</link></item>' for i,t in self.entries)+'</channel></rss>').encode();self.send_response(200);self.end_headers();self.wfile.write(b)
class Test(unittest.TestCase):
 def test_workflow(self):
  radar.init(); srv=HTTPServer(('127.0.0.1',0),Feed);threading.Thread(target=srv.serve_forever,daemon=True).start()
  with radar.db() as c:c.execute('UPDATE config SET url=?,words=?',(f'http://127.0.0.1:{srv.server_port}/feed','AI'))
  for expected in [1,0,1]:
   if expected==1 and len(Feed.entries)==2 and getattr(self,'ran',False):Feed.entries.append(('3','AI coding tool'))
   result=radar.scan();print('本地测试 RSS:',result,flush=True);self.assertEqual(result['new'],expected);self.ran=True
  with radar.db() as c:self.assertEqual(c.execute('SELECT count(*) FROM items').fetchone()[0],2)
  srv.shutdown();srv.server_close();print('PASS: 关键词过滤、重复检测、新增识别、历史存储',flush=True)
if __name__=='__main__':unittest.main()

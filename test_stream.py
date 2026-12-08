import hashlib, http.client, json, os, shutil, tempfile, threading, unittest
from pathlib import Path
import export_catalog as exporter
import server as s

class Integration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory(); base=Path(cls.tmp.name); cls.base=base
        root=base/'disk'; root.mkdir(); (root/'Filme').mkdir(); (root/'Serien'/'MacGyver'/'Staffel 1').mkdir(parents=True)
        cls.movie=root/'Filme'/'GoldenEye - 1995.mp4'; cls.movie.write_bytes(bytes(range(256))*100)
        cls.episode=root/'Serien'/'MacGyver'/'Staffel 1'/'MacGyver S01 E01.mp4'; cls.episode.write_bytes(b'episode'*200)
        home=base/'pi'; cache=home/'.cache/retrotv-remote/covers-v1'; cache.mkdir(parents=True)
        key=hashlib.sha256(repr(('tmdb-v1','movie','goldeneye','1995')).encode()).hexdigest()
        (cache/(key+'.bgra')).write_bytes(bytes([30,60,90,255])*240*320)
        s.STATE=base/'state'; s.EXPORT=base/'export'; s.CONFIG=base/'roots.json'; s.TEST_UNMOUNTED=True; s.CONFIG.write_text(json.dumps([str(root)]))
        rows=exporter.export([root],s.EXPORT,home,False); cls.rows=rows; cls.mid=next(r['id'] for r in rows if not r['series']); cls.eid=next(r['id'] for r in rows if r['series']); cls.cover=key
        s.init(); s.add_user('papa','correct-password-1'); s.add_user('rene','correct-password-2',movies=1,series=0)
        cls.http=s.Server(('127.0.0.1',0),s.Handler); cls.port=cls.http.server_address[1]; threading.Thread(target=cls.http.serve_forever,daemon=True).start()
        cls.papa,cls.pcsrf=cls.auth('papa','correct-password-1'); cls.rene,cls.rcsrf=cls.auth('rene','correct-password-2')
    @classmethod
    def tearDownClass(cls): cls.http.shutdown(); cls.http.server_close(); cls.tmp.cleanup()
    @classmethod
    def call(cls,path,body=None,cookie='',csrf='',headers=None,method=None):
        h=dict(headers or {}); data=None
        if cookie: h['Cookie']=cookie
        if body is not None: data=json.dumps(body); h.update({'Content-Type':'application/json','X-CSRF-Token':csrf})
        c=http.client.HTTPConnection('127.0.0.1',cls.port,timeout=5); c.request(method or ('POST' if body is not None else 'GET'),path,data,h); r=c.getresponse(); result=(r.status,dict(r.getheaders()),r.read()); c.close(); return result
    @classmethod
    def auth(cls,user,pw):
        st,h,b=cls.call('/api/login',{'name':user,'password':pw}); assert st==200,(st,b); assert 'Secure; HttpOnly; SameSite=Strict' in h['Set-Cookie']; return h['Set-Cookie'].split(';')[0],json.loads(b)['csrf']
    def get(self,path,user=None): return self.call(path,cookie=user or self.papa)
    def post(self,path,body,user=None,csrf=None): return self.call(path,body,user or self.papa,self.pcsrf if csrf is None else csrf)
    def test_health_and_web_version(self):
        st,h,b=self.call('/health'); self.assertEqual(st,200); self.assertEqual(json.loads(b)['version'],s.VERSION); self.assertIn('media_idle',json.loads(b)); self.assertEqual(h['Cache-Control'],'no-store')
        st,h,b=self.call('/'); self.assertEqual(st,200); self.assertIn(('content="'+s.VERSION+'"').encode(),b); self.assertNotIn(b'__STREAM_VERSION__',b)
        self.get('/media/'+self.mid); self.assertFalse(json.loads(self.call('/health')[2])['media_idle'])
    def test_auth_required_and_path_traversal(self):
        for path in ['/api/catalog','/media/'+self.mid,'/art/'+self.cover]: self.assertEqual(self.call(path)[0],401)
        self.assertEqual(self.get('/media/../../etc/passwd')[0],404)
        self.assertEqual(self.get('/media/'+self.eid,self.rene)[0],404)
        self.assertEqual(self.post('/api/favorite',{'id':self.mid,'value':True},csrf='wrong')[0],403)
    def test_cover_and_search(self):
        st,_,raw=self.get('/art/'+self.cover); self.assertEqual(st,200); self.assertTrue(raw.startswith(b'\x89PNG'))
        for path,total in [('/api/catalog?view=search&q=goldeneye',1),('/api/catalog?view=series',1),('/api/catalog?view=series&group=MacGyver&season=1',1),('/api/catalog?view=series&group=MacGyver&season=2',0)]:
            st,_,body=self.get(path); self.assertEqual(st,200); d=json.loads(body); self.assertEqual(d['total'],total); self.assertNotIn('path',str(d)); self.assertNotIn(str(self.base),str(d))
    def test_http_ranges(self):
        path='/media/'+self.mid
        for value,expected,content_range in [('bytes=10-19',self.movie.read_bytes()[10:20],'bytes 10-19/25600'),('bytes=-8',self.movie.read_bytes()[-8:],'bytes 25592-25599/25600'),('bytes=25595-',self.movie.read_bytes()[-5:],'bytes 25595-25599/25600')]:
            st,h,b=self.call(path,cookie=self.papa,headers={'Range':value}); self.assertEqual(st,206); self.assertEqual(b,expected); self.assertEqual(h['Content-Range'],content_range)
        self.assertEqual(self.call(path,cookie=self.papa,headers={'Range':'bytes=999999-'})[0],416)
        self.assertEqual(self.call(path,cookie=self.papa,headers={'Range':'bytes=0-1,2-3'})[0],416)
        st,h,b=self.call(path,cookie=self.papa,method='HEAD'); self.assertEqual(st,200); self.assertEqual(int(h['Content-Length']),25600); self.assertEqual(b,b'')
        self.assertEqual(self.get(path)[2],self.movie.read_bytes())
    def test_progress_and_favorites_isolated(self):
        self.assertEqual(self.post('/api/progress',{'id':self.mid,'position':45,'duration':200,'seen':False})[0],200)
        self.assertEqual(self.post('/api/favorite',{'id':self.mid,'value':True})[0],200)
        for v in ['continue','favorites']:
            self.assertEqual(json.loads(self.get('/api/catalog?view='+v)[2])['total'],1)
            self.assertEqual(json.loads(self.get('/api/catalog?view='+v,self.rene)[2])['total'],0)
        self.assertEqual(self.post('/api/progress/remove',{'id':self.mid})[0],200)
        self.assertEqual(json.loads(self.get('/api/catalog?view=continue')[2])['total'],0)
    def test_session_revoke(self):
        token,csrf=self.auth('papa','correct-password-1')
        self.assertEqual(self.post('/api/logout',{},token,csrf)[0],200)
        self.assertEqual(self.call('/api/me',cookie=token)[0],401)
    def test_changed_file_and_symlink(self):
        row=next(r for r in self.rows if r['id']==self.eid)
        target=self.episode.with_suffix('.bak'); self.episode.rename(target); self.episode.symlink_to(target)
        try: self.assertEqual(self.get('/media/'+self.eid)[0],404)
        finally: self.episode.unlink(); target.rename(self.episode)
    def test_disabled_user(self):
        with s.tx() as c: c.execute("UPDATE users SET enabled=0 WHERE name='rene'")
        try: self.assertEqual(self.call('/api/me',cookie=self.rene)[0],401)
        finally:
            with s.tx() as c: c.execute("UPDATE users SET enabled=1 WHERE name='rene'")
    def test_media_config_revocation(self):
        text=s.CONFIG.read_text(); s.CONFIG.write_text('[]')
        try: self.assertEqual(self.get('/media/'+self.mid)[0],404)
        finally: s.CONFIG.write_text(text)
if __name__=='__main__': unittest.main(verbosity=2)

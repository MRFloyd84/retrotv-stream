#!/usr/bin/env python3
"""Private RetroTV Stream. Only loopback HTTP; TLS via Tailscale Serve."""
import argparse, contextlib, getpass, hashlib, hmac, http.cookies, http.server, json, math, mimetypes, os, re, secrets, sqlite3, stat, threading, time, urllib.parse
from pathlib import Path
from socketserver import ThreadingMixIn

BASE=Path(__file__).resolve().parent
VERSION=(BASE/'VERSION').read_text().strip()
STATE=Path(os.environ.get('RETROTV_STREAM_STATE','/var/lib/retrotv-stream'))
EXPORT=Path(os.environ.get('RETROTV_STREAM_EXPORT','/var/lib/retrotv-stream-export'))
CONFIG=Path(os.environ.get('RETROTV_STREAM_CONFIG','/etc/retrotv-stream/roots.json'))
PORT=int(os.environ.get('RETROTV_STREAM_PORT','8080'))
TEST_UNMOUNTED=os.environ.get('RETROTV_STREAM_TEST_UNMOUNTED')=='1'
ID=re.compile(r'[a-f0-9]{64}\Z'); USER=re.compile(r'[A-Za-z0-9_.-]{1,40}\Z')
SESSION_AGE=30*86400; ITER=600000

def db():
    c=sqlite3.connect(STATE/'stream.sqlite3',timeout=5); c.row_factory=sqlite3.Row; c.execute('PRAGMA foreign_keys=ON'); return c
@contextlib.contextmanager
def tx():
    c=db()
    try:
        with c: yield c
    finally: c.close()

def init():
    STATE.mkdir(mode=0o700,parents=True,exist_ok=True)
    with tx() as c:
        c.execute('PRAGMA journal_mode=WAL')
        c.executescript('''CREATE TABLE IF NOT EXISTS users(name TEXT PRIMARY KEY, salt TEXT NOT NULL, hash TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 1, movies INTEGER NOT NULL DEFAULT 1, series INTEGER NOT NULL DEFAULT 1);
        CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY, name TEXT NOT NULL REFERENCES users(name) ON DELETE CASCADE, csrf TEXT NOT NULL, expires REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS progress(name TEXT NOT NULL REFERENCES users(name) ON DELETE CASCADE, id TEXT NOT NULL, stamp INTEGER NOT NULL, size INTEGER NOT NULL, position REAL NOT NULL, duration REAL NOT NULL, seen INTEGER NOT NULL, updated REAL NOT NULL, PRIMARY KEY(name,id));
        CREATE TABLE IF NOT EXISTS favorites(name TEXT NOT NULL REFERENCES users(name) ON DELETE CASCADE, id TEXT NOT NULL, PRIMARY KEY(name,id));''')

def password_hash(password,salt): return hashlib.pbkdf2_hmac('sha256',password.encode(),bytes.fromhex(salt),ITER).hex()
def token_hash(t): return hashlib.sha256(t.encode()).hexdigest()
def add_user(name,password,movies=1,series=1):
    if not USER.fullmatch(name) or not 12<=len(password)<=256: raise ValueError('Benutzername 1–40 Zeichen (A-Z, 0-9, ._-), Passwort mindestens 12 Zeichen.')
    salt=secrets.token_hex(16)
    with tx() as c: c.execute('INSERT INTO users(name,salt,hash,movies,series) VALUES (?,?,?,?,?)',(name,salt,password_hash(password,salt),movies,series))

def login(name,password):
    with tx() as c: user=c.execute('SELECT * FROM users WHERE name=?',(name,)).fetchone()
    salt=user['salt'] if user else '00'*16
    ok=hmac.compare_digest(password_hash(password,salt),user['hash'] if user else '00'*32)
    if not ok or not user or not user['enabled']: return None
    t=secrets.token_urlsafe(32); csrf=secrets.token_urlsafe(24)
    with tx() as c:
        c.execute('DELETE FROM sessions WHERE expires<?',(time.time(),))
        c.execute('INSERT INTO sessions VALUES (?,?,?,?)',(token_hash(t),name,csrf,time.time()+SESSION_AGE))
    return t,csrf

def get_session(t):
    if not t or len(t)>100: return None
    with tx() as c:
        return c.execute('SELECT u.name,u.movies,u.series,s.csrf FROM sessions s JOIN users u ON u.name=s.name WHERE s.token=? AND s.expires>? AND u.enabled=1',(token_hash(t),time.time())).fetchone()

class Catalog:
    def __init__(self): self.lock=threading.Lock(); self.stamp=None; self.rows={}
    def get(self):
        with self.lock:
            p=EXPORT/'catalog.json'
            try:
                stamp=(p.stat().st_mtime_ns,CONFIG.stat().st_mtime_ns)
                if self.stamp!=stamp:
                    roots=set(json.loads(CONFIG.read_text())); data=json.loads(p.read_text()); self.rows={r['id']:r for r in data['rows'] if ID.fullmatch(r['id']) and r['root'] in roots}; self.stamp=stamp
            except (OSError,ValueError,KeyError,TypeError): self.rows={}; self.stamp=None
            return self.rows
CAT=Catalog()
def allowed(r,u): return bool(r and (u['series'] if r['series'] else u['movies']))
def visible(r,p=None,fav=False):
    fields=('id','title','series','season','episode','collection','year','cover','meta','size')
    out={k:r[k] for k in fields if k in r}; out['favorite']=fav
    if p and p['stamp']==r['mtime_ns'] and p['size']==r['size']:
        out['progress']={k:p[k] for k in ('position','duration','seen','updated')}
    return out

def open_media(r):
    # Walk all components using openat + O_NOFOLLOW. Only catalogued, unchanged files.
    root=Path(r['root']); path=Path(r['path']); rel=path.relative_to(root)
    if not rel.parts or any(p in ('.','..') for p in rel.parts) or not root.is_absolute(): raise OSError('Invalid path')
    if not TEST_UNMOUNTED and not root.is_mount(): raise OSError('Drive offline')
    fd=os.open('/',os.O_RDONLY|os.O_DIRECTORY)
    try:
        for part in root.parts[1:]+rel.parts[:-1]:
            new=os.open(part,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=fd); os.close(fd); fd=new
        filefd=os.open(rel.parts[-1],os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=fd)
    finally: os.close(fd)
    try:
        s=os.fstat(filefd)
        if not stat.S_ISREG(s.st_mode) or (s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns)!=(r['dev'],r['ino'],r['size'],r['mtime_ns']): raise OSError('Media changed')
        return os.fdopen(filefd,'rb')
    except BaseException: os.close(filefd); raise

def byte_range(header,size):
    if not header: return 0,size-1,200
    m=re.fullmatch(r'bytes=(\d{0,20})-(\d{0,20})',header)
    if not m or not any(m.groups()): raise ValueError('range')
    a,b=m.groups()
    if not a:
        n=int(b)
        if not n: raise ValueError('range')
        return max(0,size-n),size-1,206
    start=int(a); end=min(size-1,int(b)) if b else size-1
    if start>=size or start>end: raise ValueError('range')
    return start,end,206

MEDIA_LOCK=threading.Lock(); MEDIA_ACTIVE=0; MEDIA_LAST=0.0
STREAMS=threading.BoundedSemaphore(4); AUTH=threading.BoundedSemaphore(2); FAIL={}; FAIL_LOCK=threading.Lock()
MIME={'.mp4':'video/mp4','.m4v':'video/mp4','.mkv':'video/x-matroska','.webm':'video/webm','.mov':'video/quicktime','.avi':'video/x-msvideo','.ts':'video/mp2t','.mpg':'video/mpeg','.mpeg':'video/mpeg','.wmv':'video/x-ms-wmv'}
class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version='HTTP/1.1'; server_version='RetroTVStream/'+VERSION; sys_version=''
    def setup(self): super().setup(); self.connection.settimeout(30)
    def log_message(self,fmt,*args): pass # no paths, credentials or session tokens in logs
    def reply(self,status,data=b'',mime='application/json; charset=utf-8',headers=()):
        self.send_response(status); self.send_header('Content-Type',mime); self.send_header('Content-Length',str(len(data))); self.send_header('Cache-Control','no-store'); self.send_header('X-Content-Type-Options','nosniff'); self.send_header('Referrer-Policy','no-referrer'); self.send_header('X-Frame-Options','DENY'); self.send_header('Content-Security-Policy',"default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; media-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        for k,v in headers: self.send_header(k,v)
        self.end_headers()
        if self.command!='HEAD': self.wfile.write(data)
    def js(self,data,status=200,headers=()): self.reply(status,json.dumps(data,ensure_ascii=False,separators=(',',':')).encode(),headers=headers)
    def error(self,status,message): self.js({'error':message},status)
    def cookie(self):
        try:
            c=http.cookies.SimpleCookie(self.headers.get('Cookie','')); return c['rtv_session'].value if 'rtv_session' in c else ''
        except http.cookies.CookieError: return ''
    def body(self):
        if self.headers.get_content_type()!='application/json' or self.headers.get('Transfer-Encoding'): raise ValueError('JSON erforderlich')
        n=int(self.headers.get('Content-Length','0'))
        if not 0<n<=8192: raise ValueError('Ungültige Größe')
        v=json.loads(self.rfile.read(n));
        if not isinstance(v,dict): raise ValueError('JSON Objekt erforderlich')
        return v
    def do_HEAD(self): self.do_GET()
    def do_GET(self):
        try: self.get()
        except (BrokenPipeError,ConnectionResetError,TimeoutError): pass
        except (OSError,ValueError,sqlite3.Error): self.error(503,'Dienst vorübergehend nicht verfügbar')
    def get(self):
        url=urllib.parse.urlsplit(self.path); path=url.path; q=urllib.parse.parse_qs(url.query,max_num_fields=12)
        static={'/':'index.html','/app.js':'app.js','/style.css':'style.css','/logo.png':'logo.png','/icon.png':'icon.png','/manifest.webmanifest':'manifest.webmanifest','/sw.js':'sw.js'}
        if path in static:
            p=BASE/'web'/static[path]; raw=p.read_bytes()
            if path=='/': raw=raw.replace(b'__STREAM_VERSION__',VERSION.encode('ascii'))
            return self.reply(200,raw,mimetypes.guess_type(p)[0] or 'application/octet-stream')
        if path=='/health':
            with tx() as c: c.execute('SELECT name FROM users LIMIT 1').fetchall()
            with MEDIA_LOCK: idle=MEDIA_ACTIVE==0 and time.monotonic()-MEDIA_LAST>=120
            return self.js({'ok':True,'version':VERSION,'media_idle':idle})
        u=get_session(self.cookie())
        if not u: return self.error(401,'Anmeldung erforderlich')
        if path=='/api/me': return self.js({'name':u['name'],'csrf':u['csrf']})
        rows=CAT.get()
        if path=='/api/catalog':
            view=q.get('view',['movies'])[0]; term=q.get('q',[''])[0][:150].casefold(); group=q.get('group',[''])[0]; offset=max(0,min(100000,int(q.get('offset',['0'])[0]))); limit=48
            with tx() as c:
                prog={p['id']:p for p in c.execute('SELECT * FROM progress WHERE name=?',(u['name'],))}; fav={p['id'] for p in c.execute('SELECT id FROM favorites WHERE name=?',(u['name'],))}
            rr=[r for r in rows.values() if allowed(r,u)]
            if view=='movies': rr=[r for r in rr if not r['series']]
            elif view=='series': rr=[r for r in rr if r['series']]
            elif view=='collections': rr=[r for r in rr if r['collection'] and not r['series']]
            elif view=='continue':
                rr=[r for r in rr if r['id'] in prog and prog[r['id']]['stamp']==r['mtime_ns'] and prog[r['id']]['size']==r['size'] and not prog[r['id']]['seen'] and prog[r['id']]['position']>=10]; rr.sort(key=lambda r:-prog[r['id']]['updated'])
            elif view=='favorites': rr=[r for r in rr if r['id'] in fav]
            elif view=='discover': rr.sort(key=lambda r:hashlib.sha256((time.strftime('%Y-%m-%d')+r['id']).encode()).digest()); rr=rr[:48]
            elif view!='search': return self.error(400,'Unbekannter Bereich')
            if term: rr=[r for r in rr if all(w in ' '.join(str(r.get(k,'')) for k in ('title','series','collection','year')).casefold() for w in term.split())]
            if view in ('series','collections'):
                field='series' if view=='series' else 'collection'
                if group:
                    rr=sorted([r for r in rr if r[field]==group],key=lambda r:(r.get('season') or 0,r.get('episode') or 0,r['title'].casefold()))
                    seasons=sorted({r['season'] for r in rr if r['season'] is not None}) if view=='series' else []
                    season=q.get('season',[''])[0]
                    if season: rr=[r for r in rr if str(r['season'])==season]
                else:
                    groups={}
                    for r in rr:
                        g=groups.setdefault(r[field],{'group':r[field],'title':r[field],'cover':'','count':0}); g['count']+=1; g['cover']=g['cover'] or r['cover']
                    items=sorted(groups.values(),key=lambda g:g['title'].casefold()); return self.js({'items':items[offset:offset+limit],'total':len(items),'offset':offset})
            return self.js({'items':[visible(r,prog.get(r['id']),r['id'] in fav) for r in rr[offset:offset+limit]],'total':len(rr),'offset':offset,'seasons':locals().get('seasons',[])})
        if path.startswith('/art/'):
            key=path[5:]
            if not ID.fullmatch(key) or not any(r['cover']==key and allowed(r,u) for r in rows.values()): return self.error(404,'Cover nicht verfügbar')
            p=EXPORT/'art'/(key+'.png')
            if not p.is_file(): return self.error(404,'Cover nicht verfügbar')
            return self.reply(200,p.read_bytes(),'image/png')
        if path.startswith('/media/'):
            r=rows.get(path[7:]);
            if not allowed(r,u): return self.error(404,'Medium nicht verfügbar')
            return self.stream(r)
        return self.error(404,'Nicht gefunden')
    def stream(self,r):
        global MEDIA_ACTIVE, MEDIA_LAST
        if not STREAMS.acquire(False): return self.error(503,'Zu viele gleichzeitige Streams')
        with MEDIA_LOCK: MEDIA_ACTIVE+=1; MEDIA_LAST=time.monotonic()
        try:
            try: f=open_media(r)
            except OSError: return self.error(404,'Datei offline, geändert oder nicht lesbar')
            with f:
                size=r['size']; mime=MIME.get(Path(r['path']).suffix.lower(),'application/octet-stream')
                try: start,end,status=byte_range(self.headers.get('Range'),size)
                except ValueError: return self.reply(416,b'',mime,[('Content-Range',f'bytes */{size}'),('Accept-Ranges','bytes')])
                self.send_response(status); self.send_header('Content-Type',mime); self.send_header('Accept-Ranges','bytes'); self.send_header('Content-Length',str(end-start+1)); self.send_header('Cache-Control','private, no-store'); self.send_header('X-Content-Type-Options','nosniff')
                if status==206: self.send_header('Content-Range',f'bytes {start}-{end}/{size}')
                self.end_headers()
                if self.command=='HEAD': return
                f.seek(start); left=end-start+1; check=time.monotonic()+15
                try:
                    while left:
                        if time.monotonic()>=check:
                            user=get_session(self.cookie())
                            if not user or not allowed(CAT.get().get(r['id']),user): self.close_connection=True; break
                            check=time.monotonic()+15
                        chunk=f.read(min(left,256*1024))
                        if not chunk: self.close_connection=True; break
                        self.wfile.write(chunk); left-=len(chunk)
                except (OSError,TimeoutError): self.close_connection=True
        finally:
            with MEDIA_LOCK: MEDIA_ACTIVE-=1; MEDIA_LAST=time.monotonic()
            STREAMS.release()
    def do_POST(self):
        try: self.post()
        except (BrokenPipeError,ConnectionResetError,TimeoutError): pass
        except (ValueError,TypeError,KeyError,OverflowError): self.close_connection=True; self.error(400,'Ungültige Anfrage')
        except (OSError,sqlite3.Error): self.error(503,'Dienst vorübergehend nicht verfügbar')
    def post(self):
        if self.headers.get('Sec-Fetch-Site')=='cross-site': self.close_connection=True; return self.error(403,'Fremder Ursprung')
        data=self.body(); path=urllib.parse.urlsplit(self.path).path
        if path=='/api/login':
            name=data.get('name',''); password=data.get('password','')
            if not isinstance(name,str) or not isinstance(password,str) or not USER.fullmatch(name) or len(password)>256: return self.error(401,'Anmeldung fehlgeschlagen')
            # Global bounded attempt rate also works behind loopback reverse proxy.
            now=time.monotonic()
            with FAIL_LOCK:
                attempts=FAIL.setdefault('all',[]); attempts[:]=[v for v in attempts if now-v<60]
                if len(attempts)>=12: return self.error(429,'Zu viele Anmeldungen, bitte später versuchen')
                attempts.append(now)
            if not AUTH.acquire(False): return self.error(429,'Bitte später versuchen')
            try: session=login(name,password)
            finally: AUTH.release()
            if not session: return self.error(401,'Anmeldung fehlgeschlagen')
            token,csrf=session; return self.js({'name':name,'csrf':csrf},headers=[('Set-Cookie',f'rtv_session={token}; Path=/; Max-Age={SESSION_AGE}; Secure; HttpOnly; SameSite=Strict')])
        u=get_session(self.cookie())
        if not u: return self.error(401,'Anmeldung erforderlich')
        if not hmac.compare_digest(self.headers.get('X-CSRF-Token',''),u['csrf']): return self.error(403,'Ungültige Sitzung')
        if path=='/api/logout':
            with tx() as c: c.execute('DELETE FROM sessions WHERE token=?',(token_hash(self.cookie()),))
            return self.js({'ok':True},headers=[('Set-Cookie','rtv_session=; Path=/; Max-Age=0; Secure; HttpOnly; SameSite=Strict')])
        ident=data.get('id'); r=CAT.get().get(ident) if isinstance(ident,str) else None
        if not allowed(r,u): return self.error(404,'Medium nicht verfügbar')
        with tx() as c:
            if path=='/api/favorite':
                if data.get('value') is True: c.execute('INSERT OR IGNORE INTO favorites VALUES (?,?)',(u['name'],ident))
                else: c.execute('DELETE FROM favorites WHERE name=? AND id=?',(u['name'],ident))
            elif path=='/api/progress/remove': c.execute('DELETE FROM progress WHERE name=? AND id=?',(u['name'],ident))
            elif path=='/api/progress':
                pos=float(data['position']); dur=float(data['duration']); seen=int(data.get('seen') is True)
                if not math.isfinite(pos) or not math.isfinite(dur) or not 0<=pos<=dur or not 0<dur<=604800: return self.error(400,'Ungültiger Fortschritt')
                if seen and pos<dur-5: return self.error(400,'Ungültiges Filmende')
                c.execute('INSERT OR REPLACE INTO progress VALUES (?,?,?,?,?,?,?,?)',(u['name'],ident,r['mtime_ns'],r['size'],pos,dur,seen,time.time()))
            else: return self.error(404,'Nicht gefunden')
        return self.js({'ok':True})

class Server(http.server.ThreadingHTTPServer):
    daemon_threads=True; request_queue_size=32
    def __init__(self,*args): self.slots=threading.BoundedSemaphore(32); super().__init__(*args)
    def process_request(self,request,address):
        if not self.slots.acquire(False): self.shutdown_request(request); return
        try: super().process_request(request,address)
        except BaseException: self.slots.release(); raise
    def process_request_thread(self,request,address):
        try: super().process_request_thread(request,address)
        finally: self.slots.release()

def main():
    p=argparse.ArgumentParser(); sub=p.add_subparsers(dest='cmd',required=True); sub.add_parser('serve'); sub.add_parser('users'); sub.add_parser('check-media');
    a=sub.add_parser('add-user'); a.add_argument('name'); a.add_argument('--movies-only',action='store_true'); a.add_argument('--series-only',action='store_true')
    for cmd in ('disable','enable','password'):
        a=sub.add_parser(cmd); a.add_argument('name')
    a=p.parse_args(); init()
    if a.cmd=='serve': print(f'RetroTV Stream {VERSION} auf 127.0.0.1:{PORT}',flush=True); Server(('127.0.0.1',PORT),Handler).serve_forever()
    elif a.cmd=='check-media':
        rows=CAT.get(); n=0
        for r in rows.values():
            try:
                with open_media(r): n+=1
            except OSError: pass
        print(f'{n}/{len(rows)} Mediendateien lesbar'); raise SystemExit(0 if rows and n==len(rows) else 1)
    elif a.cmd=='users':
        with tx() as c:
            for u in c.execute('SELECT name,enabled,movies,series FROM users'): print(dict(u))
    elif a.cmd in ('add-user','password'):
        pw=getpass.getpass('Passwort (mind. 12 Zeichen): '); again=getpass.getpass('Wiederholen: ')
        if pw!=again or not 12<=len(pw)<=256: raise SystemExit('Passwörter stimmen nicht überein oder Länge ungültig.')
        if a.cmd=='add-user':
            if a.movies_only and a.series_only: raise SystemExit('Nur eine Einschränkung wählen.')
            add_user(a.name,pw,int(not a.series_only),int(not a.movies_only))
        else:
            salt=secrets.token_hex(16)
            with tx() as c:
                if not c.execute('UPDATE users SET salt=?,hash=? WHERE name=?',(salt,password_hash(pw,salt),a.name)).rowcount: raise SystemExit('Benutzer unbekannt')
                c.execute('DELETE FROM sessions WHERE name=?',(a.name,))
    else:
        with tx() as c:
            if not c.execute('UPDATE users SET enabled=? WHERE name=?',(int(a.cmd=='enable'),a.name)).rowcount: raise SystemExit('Benutzer unbekannt')
            c.execute('DELETE FROM sessions WHERE name=?',(a.name,))
if __name__=='__main__': main()

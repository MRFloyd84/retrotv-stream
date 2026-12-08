#!/usr/bin/env python3
"""Root-owned release updater. No execution of downloaded install scripts."""
import argparse, ast, ctypes, fcntl, json, os, re, shutil, subprocess, tempfile, time, urllib.request, urllib.parse, zipfile
from pathlib import Path
BASE=Path('/opt/retrotv-stream')
PREV=BASE.with_name('retrotv-stream-previous')
CONF=Path('/etc/retrotv-stream/updates.json')
KEY=CONF.with_name('release-public.pem')
STATE=Path('/var/lib/retrotv-stream-updater')
SERV='retrotv-stream.service'; EXPORT='retrotv-stream-export.service'; TIMER='retrotv-stream-export.timer'
FILES={'VERSION','server.py','media_layout.py','export_catalog.py'}|{'web/'+n for n in ('index.html','app.js','style.css','logo.png','icon.png','manifest.webmanifest','sw.js')}
MAX=32*1024*1024

def version(s):
    if not re.fullmatch(r'(0|[1-9]\d{0,3})\.(0|[1-9]\d{0,3})\.(0|[1-9]\d{0,3})',s): raise ValueError('Ungültige Version: '+s)
    return tuple(map(int,s.split('.')))

def installed(p=None):
    if p is None: p=BASE
    f=p/'VERSION'
    if f.is_file(): return f.read_text().strip()
    if (p/'server.py').is_file() and "server_version='RetroTVStream/0.9.0'" in (p/'server.py').read_text(): return '0.9.0'
    raise RuntimeError('Keine bekannte Installation: '+str(p))

def run(*args): subprocess.run(args,check=True,timeout=60)
def atomic_json(path,data):
    tmp=path.with_suffix('.tmp'); tmp.write_text(json.dumps(data)+'\n'); os.chmod(tmp,0o600)
    with tmp.open('rb') as f: os.fsync(f.fileno())
    os.replace(tmp,path); syncdir(path.parent)
def syncdir(path):
    fd=os.open(path,os.O_RDONLY|os.O_DIRECTORY)
    try: os.fsync(fd)
    finally: os.close(fd)
def exchange(a,b):
    # Linux renameat2 RENAME_EXCHANGE: no moment without the active directory.
    libc=ctypes.CDLL(None,use_errno=True); fn=libc.renameat2
    fn.argtypes=[ctypes.c_int,ctypes.c_char_p,ctypes.c_int,ctypes.c_char_p,ctypes.c_uint]; fn.restype=ctypes.c_int
    if fn(-100,os.fsencode(a),-100,os.fsencode(b),2)!=0:
        err=ctypes.get_errno(); raise OSError(err,os.strerror(err))
    syncdir(a.parent)

def health():
    with urllib.request.urlopen('http://127.0.0.1:8080/health',timeout=4) as r: return json.load(r)
def ready(v):
    for _ in range(20):
        try:
            h=health()
            if h.get('ok') is True and h.get('version')==v:
                with urllib.request.urlopen('http://127.0.0.1:8080/',timeout=4) as r:
                    if b'RetroTV' in r.read(100000): return
        except (OSError,ValueError): pass
        time.sleep(1)
    raise RuntimeError('Gesundheitsprüfung fehlgeschlagen: '+v)

def verify_extract(bundle,sig,key,dest,expected):
    run('/usr/bin/openssl','dgst','-sha256','-verify',str(key),'-signature',str(sig),str(bundle))
    with zipfile.ZipFile(bundle) as z:
        entries=z.infolist(); names=[i.filename for i in entries]
        if len(names)!=len(FILES) or set(names)!=FILES or sum(i.file_size for i in entries)>MAX: raise ValueError('Release enthält unerwartete Dateien oder Größe')
        for i in entries:
            mode=(i.external_attr>>16)&0o170000
            if i.is_dir() or mode not in (0,0o100000): raise ValueError('Keine Spezialdateien erlaubt')
            p=dest/i.filename; p.parent.mkdir(mode=0o755,exist_ok=True); p.parent.chmod(0o755); p.write_bytes(z.read(i)); p.chmod(0o644)
            with p.open('rb') as f: os.fsync(f.fileno())
    if (dest/'VERSION').read_text().strip()!=expected: raise ValueError('Release-Version stimmt nicht mit Tag überein')
    for p in dest.glob('*.py'): ast.parse(p.read_text(),filename=str(p))
    syncdir(dest/'web'); syncdir(dest)

class Redirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        u=urllib.parse.urlsplit(newurl)
        if u.scheme!='https' or u.hostname not in ('github.com','api.github.com','release-assets.githubusercontent.com','objects.githubusercontent.com'): raise ValueError('Unzulässiges Downloadziel')
        return super().redirect_request(req,fp,code,msg,headers,newurl)
OPENER=urllib.request.build_opener(Redirect())
def fetch(url,limit):
    req=urllib.request.Request(url,headers={'User-Agent':'RetroTV-Stream-Updater/1','Accept':'application/vnd.github+json' if 'api.github.com' in url else 'application/octet-stream'})
    with OPENER.open(req,timeout=25) as r:
        b=r.read(limit+1)
    if len(b)>limit: raise ValueError('Download zu groß')
    return b

def release(repo):
    if not re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+',repo): raise ValueError('Repository muss OWNER/REPO sein')
    data=json.loads(fetch('https://api.github.com/repos/'+repo+'/releases/latest',2*1024*1024))
    tag=data['tag_name']; v=tag.removeprefix('v'); version(v)
    if tag!='v'+v or data.get('draft') or data.get('prerelease'): raise ValueError('Nur stabile vX.Y.Z-Releases')
    names=['retrotv-stream-server-'+v+'.zip','retrotv-stream-server-'+v+'.zip.sig']
    assets={a['name']:a for a in data['assets']}
    for n in names:
        if n not in assets or assets[n].get('state')!='uploaded': raise ValueError('Release-Datei fehlt: '+n)
    return v, ['https://github.com/'+repo+'/releases/download/'+tag+'/'+n for n in names]

def stop():
    run('systemctl','stop',TIMER,EXPORT,SERV)
def start(v):
    run('systemctl','start',SERV); ready(v); run('systemctl','start',TIMER)

def recover():
    marker=STATE/'pending.json'
    if not marker.exists(): return
    x=json.loads(marker.read_text()); old,new=x['old'],x['new']; current=installed()
    if current==new:
        if not PREV.is_dir(): raise RuntimeError('Rollback-Kopie fehlt; manuelle Prüfung nötig')
        stop(); exchange(BASE,PREV)
    elif current==old: stop()
    else: raise RuntimeError('Unbekannter Transaktionszustand')
    start(old); atomic_json(STATE/'blocked.json',{'version':new}); marker.unlink(); syncdir(STATE)
    print('Vorheriger Stand wiederhergestellt:',old,flush=True)

def deploy(stage,v,old):
    # Stage is already verified. Keep all configuration and databases outside the swapped tree.
    if PREV.exists(): shutil.rmtree(PREV)
    os.replace(stage,PREV); syncdir(BASE.parent)
    marker=STATE/'pending.json'; atomic_json(marker,{'old':old,'new':v})
    try:
        stop(); exchange(BASE,PREV); start(v)
    except BaseException:
        recover(); raise
    marker.unlink(); syncdir(STATE)
    print('Installiert:',v,flush=True)

def main():
    p=argparse.ArgumentParser(); p.add_argument('action',choices=['check','apply','auto','rollback','status']); a=p.parse_args()
    if os.geteuid()!=0: p.error('Mit sudo ausführen')
    STATE.mkdir(mode=0o700,exist_ok=True)
    with (STATE/'lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if a.action=='status':
            print('Installiert:',installed(), 'Vorheriges Codeverzeichnis:',PREV.is_dir(),'Ausstehende Transaktion:',(STATE/'pending.json').exists()); return
        if a.action=='check' and (STATE/'pending.json').exists(): raise RuntimeError('Ausstehende Transaktion; apply/auto zur Wiederherstellung verwenden')
        if a.action!='check': recover()
        old=installed(); version(old)
        if a.action=='rollback':
            if not PREV.is_dir(): raise RuntimeError('Keine Rollback-Version')
            v=installed(PREV)
            if version(v)>=version(old): raise RuntimeError('Keine ältere Rollback-Version verfügbar')
            atomic_json(STATE/'blocked.json',{'version':old}); atomic_json(STATE/'pending.json',{'old':old,'new':v})
            try: stop(); exchange(BASE,PREV); start(v)
            except BaseException: recover(); raise
            (STATE/'pending.json').unlink(); syncdir(STATE); print('Rollback:',v); return
        repo=json.loads(CONF.read_text())['repository']; v,urls=release(repo)
        print('Installiert:',old,'GitHub:',v,flush=True)
        if version(v)<=version(old) or a.action=='check': return
        blocked=STATE/'blocked.json'
        if a.action=='auto' and blocked.exists() and version(v)<=version(json.loads(blocked.read_text())['version']): print('Version gesperrt nach Rollback; neueres Release oder manuelles apply nötig'); return
        h=health()
        if a.action=='auto' and h.get('media_idle') is not True: print('Stream aktiv/zuletzt aktiv oder alte Version: verschoben'); return
        if shutil.disk_usage(BASE.parent).free<128*1024*1024: raise RuntimeError('Zu wenig freier Speicher')
        with tempfile.TemporaryDirectory(prefix='.retrotv-update-',dir=BASE.parent) as tmp:
            t=Path(tmp); bundle=t/'release.zip'; sig=t/'release.sig'; stage=t/'payload'; stage.mkdir(mode=0o755); stage.chmod(0o755)
            bundle.write_bytes(fetch(urls[0],MAX)); sig.write_bytes(fetch(urls[1],8192)); verify_extract(bundle,sig,KEY,stage,v)
            if a.action=='auto' and health().get('media_idle') is not True: print('Stream inzwischen aktiv; verschoben'); return
            if a.action=='apply' and health().get('media_idle') is False: raise RuntimeError('Aktive oder kürzlich aktive Übertragung; später erneut versuchen')
            deploy(stage,v,old)
if __name__=='__main__': main()

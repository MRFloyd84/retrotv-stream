#!/usr/bin/env python3
"""Read-only RetroTV catalogue and existing artwork exporter. Runs as pi."""
import argparse, hashlib, json, os, shutil, struct, tempfile, zlib, stat
from pathlib import Path
from media_layout import media_scan, cover_movie_query, MEDIA_ROOTS

def atomic(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        name=f.name; f.write(data); f.flush(); os.fchmod(f.fileno(),0o640)
    try: os.replace(name,path)
    finally: Path(name).unlink(missing_ok=True)

def chunk(t,b): return struct.pack('!I',len(b))+t+b+struct.pack('!I',zlib.crc32(t+b)&0xffffffff)
def png(raw,w,h):
    if len(raw)!=w*h*4: raise ValueError('BGRA size')
    rgb=bytearray(w*h*3); rgb[0::3]=raw[2::4]; rgb[1::3]=raw[1::4]; rgb[2::3]=raw[0::4]
    stride=w*3; data=b''.join(b'\0'+rgb[i:i+stride] for i in range(0,len(rgb),stride))
    return b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('!2I5B',w,h,8,2,0,0,0))+chunk(b'IDAT',zlib.compress(data,3))+chunk(b'IEND',b'')

def identity(row):
    p=Path(row['path']); s=p.stat(); row.update(size=s.st_size,mtime_ns=s.st_mtime_ns,dev=s.st_dev,ino=s.st_ino)
    return hashlib.sha256(os.fsencode(str(p))).hexdigest()

def export(roots,out,home,require_mount=True):
    out.mkdir(exist_ok=True,parents=True); art=out/'art'; art.mkdir(mode=0o2750,exist_ok=True)
    rows,active,errors=media_scan(roots,require_mount=require_mount)
    if not active: raise RuntimeError('Keine freigegebenen Medienlaufwerke online; bisheriger Katalog bleibt erhalten.')
    cache=home/'.cache/retrotv-remote/covers-v1'; meta=home/'.cache/retrotv-remote/media-details'; exported={}; records=[]; used=set()
    for r in rows:
        try: r['id']=identity(r)
        except OSError: continue
        r['root']=next(str(root) for root in roots if Path(r['path']).is_relative_to(root))
        kind='tv' if r['series'] else 'movie'; query=r['series'] or cover_movie_query(r['title'],r['year']); year='' if r['series'] else r['year']
        key=hashlib.sha256(repr(('tmdb-v1',kind,query.casefold(),year)).encode()).hexdigest()
        if key not in exported:
            src=cache/(key+'.bgra'); dest=art/(key+'.png')
            try:
                st=src.stat()
                if st.st_size!=240*320*4: raise ValueError('Invalid cover')
                if not dest.exists() or dest.stat().st_mtime_ns<st.st_mtime_ns:
                    if shutil.disk_usage(out).free<2*1024**3: raise OSError('reserve')
                    atomic(dest,png(src.read_bytes(),240,320))
                exported[key]=key
            except (OSError,ValueError): exported[key]=key if dest.is_file() else ''
        r['cover']=exported[key]; used.add(r['cover'])
        mk=(kind,query,year,r['season'],r['episode']) if r['series'] else (kind,query,year,None,None)
        digest=hashlib.sha256(repr(('details-v1',mk)).encode()).hexdigest()
        try:
            raw=(meta/(digest+'.json')).read_bytes(); data=json.loads(raw) if len(raw)<200000 else {}
            if isinstance(data,dict):
                # Existing cache may wrap the payload. Only publish allowlisted display fields.
                data=data.get('data',data)
                r['meta']={k:data[k] for k in ('title','episode_title','year','overview','genres','runtime','rating') if k in data}
        except (OSError,ValueError,TypeError): pass
        records.append(r)
    atomic(out/'catalog.json',json.dumps({'rows':records,'active':active,'errors':errors},ensure_ascii=False,separators=(',',':')).encode())
    print(f'{len(records)} Medien, {active} Laufwerke, {len(used-{""})} Cover, {errors} Scanfehler')
    # Do not remove art while a client may be serving it. Explicit maintenance can clean old PNGs.
    return records

if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('--config',default='/etc/retrotv-stream/roots.json'); p.add_argument('--out',default='/var/lib/retrotv-stream-export'); a=p.parse_args()
    roots=[Path(x) for x in json.loads(Path(a.config).read_text())]
    if not roots or any(r not in MEDIA_ROOTS for r in roots): raise SystemExit('Ungültige Medienfreigabe.')
    export(roots,Path(a.out),Path.home())

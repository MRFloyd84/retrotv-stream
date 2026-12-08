#!/usr/bin/env python3
"""Package and sign locally, optionally publish through authenticated gh CLI."""
import argparse, os, re, subprocess, zipfile
from pathlib import Path
from updater import FILES,version
ROOT=Path(__file__).resolve().parent.parent
p=argparse.ArgumentParser(); p.add_argument('--key',required=True,type=Path); p.add_argument('--out',type=Path,default=Path('dist')); p.add_argument('--repo'); a=p.parse_args()
v=(ROOT/'VERSION').read_text().strip(); version(v)
if a.repo and not re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+',a.repo): p.error('OWNER/REPO erwartet')
if a.repo:
    subprocess.run(['git','-C',str(ROOT),'diff','--quiet','v'+v,'--',*sorted(FILES)],check=True)
    tagged=subprocess.check_output(['git','-C',str(ROOT),'rev-parse','v'+v+'^{commit}'],text=True).strip()
    head=subprocess.check_output(['git','-C',str(ROOT),'rev-parse','HEAD'],text=True).strip()
    if tagged!=head: p.error('HEAD muss dem Release-Tag entsprechen')
    for name in sorted(FILES):
        content=subprocess.check_output(['git','-C',str(ROOT),'show','v'+v+':'+name])
        if content!=(ROOT/name).read_bytes(): p.error('Datei entspricht nicht dem Tag: '+name)
if not a.key.is_file(): p.error('Privater Signaturschlüssel fehlt')
if a.key.resolve().is_relative_to(ROOT): p.error('Privater Schlüssel darf nicht im Repository liegen')
a.out.mkdir(parents=True,exist_ok=True); z=a.out/('retrotv-stream-server-'+v+'.zip'); sig=z.with_suffix('.zip.sig')
with zipfile.ZipFile(z,'w',compression=zipfile.ZIP_DEFLATED) as f:
    for name in sorted(FILES): f.write(ROOT/name,name)
subprocess.run(['openssl','dgst','-sha256','-sign',str(a.key),'-out',str(sig),str(z)],check=True)
print(z,sig,sep='\n')
if a.repo:
    subprocess.run(['gh','release','create','v'+v,str(z),str(sig),'--repo',a.repo,'--title','RetroTV Stream v'+v,'--notes','Signiertes Server- und Web-App-Update.','--verify-tag'],check=True)

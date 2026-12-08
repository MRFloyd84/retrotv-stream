"""Optional real MP4 transport and decoder test; ffmpeg required."""
import tempfile, subprocess, threading, json, http.client, hashlib
from pathlib import Path
import export_catalog as exporter
import server as s
with tempfile.TemporaryDirectory() as d:
    base=Path(d); root=base/'disk'; root.mkdir(); film=root/'Testfilm - 1995.mp4'
    subprocess.run(['ffmpeg','-hide_banner','-loglevel','error','-f','lavfi','-i','testsrc2=size=320x180:rate=20','-f','lavfi','-i','sine=frequency=440:sample_rate=44100','-t','5','-c:v','libx264','-preset','ultrafast','-pix_fmt','yuv420p','-c:a','aac','-movflags','+faststart',str(film)],check=True)
    s.STATE=base/'state'; s.EXPORT=base/'export'; s.CONFIG=base/'roots.json'; s.CONFIG.write_text(json.dumps([str(root)])); s.TEST_UNMOUNTED=True
    rows=exporter.export([root],s.EXPORT,base,False); s.init(); s.add_user('papa','correct-password-1')
    srv=s.Server(('127.0.0.1',0),s.Handler); threading.Thread(target=srv.serve_forever,daemon=True).start()
    try:
        c=http.client.HTTPConnection('127.0.0.1',srv.server_address[1]); c.request('POST','/api/login',json.dumps({'name':'papa','password':'correct-password-1'}),{'Content-Type':'application/json'}); r=c.getresponse(); cookie=r.getheader('Set-Cookie').split(';')[0]; assert r.status==200; r.read(); c.close()
        url=f'http://127.0.0.1:{srv.server_address[1]}/media/{rows[0]["id"]}'
        cmd=['ffmpeg','-nostdin','-v','error','-headers','Cookie: '+cookie+'\r\n','-ss','2','-i',url,'-t','2','-map','0:v:0','-map','0:a:0','-f','null','-']
        subprocess.run(cmd,check=True,timeout=20); print('HTTP MP4: authentifizierter Abruf, Seek, H.264- und AAC-Dekodierung erfolgreich.')
    finally: srv.shutdown(); srv.server_close()

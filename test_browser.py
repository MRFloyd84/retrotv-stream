"""Optional browser smoke test (requires chromium, playwright and ffmpeg)."""
import tempfile, subprocess, threading, json, os, time
from pathlib import Path
from playwright.sync_api import sync_playwright
import export_catalog as exporter
import server as s
with tempfile.TemporaryDirectory() as d:
    base=Path(d); root=base/'disk'; root.mkdir(); (root/'Filme').mkdir()
    film=root/'Filme'/'Testfilm - 1995.mp4'
    subprocess.run(['ffmpeg','-hide_banner','-loglevel','error','-f','lavfi','-i','testsrc2=size=320x180:rate=20','-f','lavfi','-i','sine=frequency=440:sample_rate=44100','-t','40','-c:v','libx264','-preset','ultrafast','-pix_fmt','yuv420p','-c:a','aac','-movflags','+faststart',str(film)],check=True)
    s.STATE=base/'state'; s.EXPORT=base/'export'; s.CONFIG=base/'roots.json'; s.CONFIG.write_text(json.dumps([str(root)])); s.TEST_UNMOUNTED=True
    exporter.export([root],s.EXPORT,base,False); s.init(); s.add_user('papa','correct-password-1')
    http=s.Server(('127.0.0.1',0),s.Handler); threading.Thread(target=http.serve_forever,daemon=True).start()
    try:
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path='/usr/bin/chromium',headless=True,args=['--no-sandbox','--disable-dev-shm-usage','--autoplay-policy=no-user-gesture-required'])
            page=browser.new_page(viewport={'width':1280,'height':720}); errors=[]; page.on('pageerror',lambda e: errors.append(str(e)))
            page.goto(f'http://localhost:{http.server_address[1]}/'); page.locator('#name').fill('papa'); page.locator('#password').fill('correct-password-1'); page.get_by_role('button',name='Anmelden',exact=True).click(); page.locator('#app').wait_for(state='visible'); page.locator('#grid .card').first.wait_for();
            page.get_by_role('button',name='Suche',exact=True).click(); page.locator('#search').fill('Testfilm'); page.get_by_role('button',name='Suchen',exact=True).click(); page.locator('#grid .card').first.click(); page.get_by_role('button',name='Zur Merkliste',exact=True).click(); page.get_by_role('button',name='Aus Merkliste entfernen',exact=True).wait_for(); page.get_by_role('button',name='Von Anfang an',exact=False).click(); page.wait_for_function("document.querySelector('video').currentTime > .1",timeout=12000); page.evaluate("document.querySelector('video').currentTime=18"); page.wait_for_function("document.querySelector('video').currentTime >= 18",timeout=10000); page.get_by_role('button',name='Beenden',exact=True).click(); page.get_by_role('button',name='Weiterschauen',exact=True).click(); page.locator('#grid .card').first.wait_for(); page.locator('#grid .card').first.click(); page.get_by_role('button',name='Fortsetzen',exact=False).wait_for(); page.get_by_role('button',name='Zurück',exact=True).click(); page.get_by_role('button',name='Merkliste',exact=True).click(); page.locator('#grid .card').first.wait_for(); page.get_by_role('button',name='Abmelden',exact=True).click(); page.locator('#login').wait_for(state='visible'); assert not errors,errors; browser.close(); print('Browser: Anmeldung, Suche, Merkliste, MP4-Wiedergabe, Seek, Weiterschauen, Abmeldung erfolgreich.')
    finally: http.shutdown(); http.server_close()

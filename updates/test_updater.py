import json, os, shutil, subprocess, tempfile, unittest, zipfile
from pathlib import Path
from unittest.mock import patch
import updater as u
ROOT=Path(__file__).resolve().parent.parent
class UpdaterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory(); cls.keys=Path(cls.tmp.name); cls.key=cls.keys/'key'; cls.pub=cls.keys/'pub'
        subprocess.run(['openssl','genpkey','-algorithm','RSA','-pkeyopt','rsa_keygen_bits:2048','-out',str(cls.key)],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        subprocess.run(['openssl','pkey','-in',str(cls.key),'-pubout','-out',str(cls.pub)],check=True)
    @classmethod
    def tearDownClass(cls): cls.tmp.cleanup()
    def setUp(self):
        self.tmp2=tempfile.TemporaryDirectory(); self.root=Path(self.tmp2.name); self.addCleanup(self.tmp2.cleanup)
        self.bundle=self.root/'bundle.zip'; self.sig=self.root/'sig'; self.dest=self.root/'stage'; self.dest.mkdir()
        self.base=self.root/'installed'; self.base.mkdir(); (self.base/'VERSION').write_text('0.9.1'); self.prev=self.root/'previous'; self.state=self.root/'state'; self.state.mkdir()
    def make(self,version='0.9.2',extra=None):
        with zipfile.ZipFile(self.bundle,'w',zipfile.ZIP_DEFLATED) as z:
            for n in sorted(u.FILES):
                if n=='VERSION': z.writestr(n,version+'\n')
                else: z.write(ROOT/n,n)
            if extra: z.writestr(extra,'bad')
        subprocess.run(['openssl','dgst','-sha256','-sign',str(self.key),'-out',str(self.sig),str(self.bundle)],check=True)
    def test_signed_extract_and_modes(self):
        self.make(); old=os.umask(0o077)
        try: u.verify_extract(self.bundle,self.sig,self.pub,self.dest,'0.9.2')
        finally: os.umask(old)
        self.assertEqual((self.dest/'VERSION').read_text().strip(),'0.9.2'); self.assertEqual((self.dest/'web').stat().st_mode&0o777,0o755)
    def test_tampering(self):
        self.make(); self.bundle.write_bytes(self.bundle.read_bytes()+b'changed')
        with self.assertRaises(subprocess.CalledProcessError): u.verify_extract(self.bundle,self.sig,self.pub,self.dest,'0.9.2')
        self.assertEqual(list(self.dest.iterdir()),[])
    def test_path_escape_even_when_signed(self):
        self.make(extra='../escape')
        with self.assertRaises(ValueError): u.verify_extract(self.bundle,self.sig,self.pub,self.dest,'0.9.2')
        self.assertFalse((self.root/'escape').exists())
    def test_wrong_version(self):
        self.make()
        with self.assertRaises(ValueError): u.verify_extract(self.bundle,self.sig,self.pub,self.dest,'0.9.3')
    def test_version_order(self):
        self.assertGreater(u.version('0.10.0'),u.version('0.9.9'))
        for v in ['v0.9.2','0.9.02','0.9.2-beta','../x']:
            with self.assertRaises(ValueError): u.version(v)
    def test_release_asset_selection(self):
        data={'tag_name':'v0.9.2','draft':False,'prerelease':False,'assets':[{'name':'retrotv-stream-server-0.9.2.zip'+suffix,'state':'uploaded'} for suffix in ('','.sig')]}
        with patch.object(u,'fetch',return_value=json.dumps(data).encode()):
            v,urls=u.release('example/retrotv-stream'); self.assertEqual(v,'0.9.2'); self.assertTrue(urls[0].endswith('/v0.9.2/retrotv-stream-server-0.9.2.zip'))
        data['prerelease']=True
        with patch.object(u,'fetch',return_value=json.dumps(data).encode()):
            with self.assertRaises(ValueError): u.release('example/retrotv-stream')
    def test_deploy_real_exchange(self):
        (self.dest/'VERSION').write_text('0.9.2'); data=self.root/'user.sqlite3'; data.write_bytes(b'untouched')
        with patch.multiple(u,BASE=self.base,PREV=self.prev,STATE=self.state),patch.object(u,'stop'),patch.object(u,'start'):
            u.deploy(self.dest,'0.9.2','0.9.1')
        self.assertEqual((self.base/'VERSION').read_text(),'0.9.2'); self.assertEqual((self.prev/'VERSION').read_text(),'0.9.1'); self.assertEqual(data.read_bytes(),b'untouched'); self.assertFalse((self.state/'pending.json').exists())
    def test_failed_health_rollback(self):
        (self.dest/'VERSION').write_text('0.9.2')
        with patch.multiple(u,BASE=self.base,PREV=self.prev,STATE=self.state),patch.object(u,'stop'),patch.object(u,'start',side_effect=[RuntimeError('health'),None]):
            with self.assertRaises(RuntimeError): u.deploy(self.dest,'0.9.2','0.9.1')
        self.assertEqual((self.base/'VERSION').read_text(),'0.9.1'); self.assertEqual(json.loads((self.state/'blocked.json').read_text())['version'],'0.9.2'); self.assertFalse((self.state/'pending.json').exists())
    def test_recover_after_interruption(self):
        (self.base/'VERSION').write_text('0.9.2'); self.prev.mkdir(); (self.prev/'VERSION').write_text('0.9.1'); (self.state/'pending.json').write_text(json.dumps({'old':'0.9.1','new':'0.9.2'}))
        with patch.multiple(u,BASE=self.base,PREV=self.prev,STATE=self.state),patch.object(u,'stop'),patch.object(u,'start'): u.recover()
        self.assertEqual((self.base/'VERSION').read_text(),'0.9.1'); self.assertFalse((self.state/'pending.json').exists())
if __name__=='__main__': unittest.main(verbosity=2)

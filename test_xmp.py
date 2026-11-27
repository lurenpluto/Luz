import hashlib
import http.client
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from xml.dom import minidom

from album_store import AlbumDataError
from library import Library, SourceError
from server import AlbumServer, BASE
from test_server import bmp
from xmp_store import XmpStore, DC, RDF, XML, MAX_BYTES


PACKET = '''<?xpacket begin="\ufeff" id="W5M0MpCehiHzreSzNTczkc9d"?>
<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">
<rdf:Description rdf:about="" xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:xmp="http://ns.adobe.com/xap/1.0/" xmlns:crs="http://ns.adobe.com/camera-raw-settings/1.0/" xmlns:other="https://example.org/metadata/" xmp:Rating="4" crs:Exposure2012="+0.35" other:spacing="line&#10;tab&#9;return&#13;end">
<!-- retain other software's metadata --><?other keep-this?>
<other:Edit rdf:parseType="Resource"><other:Curve><![CDATA[1 < 2 & 3]]></other:Curve><other:Path>parent&#13;child</other:Path></other:Edit>
<dc:title><rdf:Alt><rdf:li xml:lang="x-default">Old title</rdf:li><rdf:li xml:lang="fr-FR">Ancien titre</rdf:li></rdf:Alt></dc:title>
<dc:description><rdf:Alt><rdf:li xml:lang="x-default">Old description</rdf:li><rdf:li xml:lang="zh-CN">已有中文</rdf:li></rdf:Alt></dc:description>
<dc:subject><rdf:Bag><rdf:li>existing</rdf:li></rdf:Bag></dc:subject>
</rdf:Description><rdf:Description rdf:about="urn:unrelated"><other:data xmlns:other="https://example.org/metadata/">unchanged</other:data></rdf:Description>
</rdf:RDF></x:xmpmeta><?xpacket end="w"?>'''


class XmpTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.base = Path(self.temp.name)
        self.root = self.base/'photos'; self.root.mkdir()
        self.photo = self.root/'IMG_0001.bmp'; bmp(self.photo)
        self.store = XmpStore(self.root, '', self.photo.name)
        self.xmp = self.root/(self.photo.name+'.xmp')
        self.before = (self.photo.read_bytes(), self.photo.stat().st_mtime_ns)

    def tearDown(self):
        self.assertEqual(self.before, (self.photo.read_bytes(), self.photo.stat().st_mtime_ns))
        self.temp.cleanup()

    def write_packet(self, packet=PACKET):
        self.xmp.write_text(packet, encoding='utf-8')

    def save(self, **changes):
        return self.store.write(self.store.read()['revision'], changes)

    def test_read_creates_nothing_and_default_filename(self):
        data = self.store.read()
        self.assertEqual(data['sidecar'], 'IMG_0001.bmp.xmp'); self.assertFalse(data['exists'])
        self.assertEqual(list(self.root.iterdir()), [self.photo])

    def test_unicode_title_description_and_flat_tags_roundtrip(self):
        data = self.save(title=' 河畔 🌄 ', description='第一行\n第二行 & < > "', tags=['旅行', '家人,朋友', '旅行'])
        self.assertEqual(data['title'], '河畔 🌄'); self.assertEqual(data['tags'], ['旅行','家人,朋友'])
        self.assertEqual(data['description'], '第一行\n第二行 & < > "')
        self.assertFalse((self.root/'.album/.write.lock').exists())

    def test_unknown_fields_languages_comments_pi_cdata_and_whitespace_retained(self):
        self.write_packet(); before = minidom.parseString(self.xmp.read_bytes())
        old = before.getElementsByTagName('rdf:Description')[0]
        self.save(title='新标题', description='New description', tags=['existing','new'])
        after = minidom.parseString(self.xmp.read_bytes()); desc = after.getElementsByTagName('rdf:Description')[0]
        for name in ('xmp:Rating', 'crs:Exposure2012', 'other:spacing'):
            self.assertEqual(desc.getAttribute(name), old.getAttribute(name))
        self.assertEqual(after.getElementsByTagName('other:Edit')[0].toxml(), before.getElementsByTagName('other:Edit')[0].toxml())
        self.assertIn('Ancien titre', self.xmp.read_text(encoding='utf-8')); self.assertIn('已有中文', self.xmp.read_text(encoding='utf-8'))
        self.assertIn('<?other keep-this?>', self.xmp.read_text(encoding='utf-8')); self.assertIn('<!-- retain', self.xmp.read_text(encoding='utf-8'))
        self.assertEqual(after.getElementsByTagName('rdf:Description')[1].toxml(), before.getElementsByTagName('rdf:Description')[1].toxml())

    def test_no_default_language_does_not_mislabel_other_language(self):
        self.write_packet(PACKET.replace('<rdf:li xml:lang="x-default">Old title</rdf:li>',''))
        self.assertEqual(self.store.read()['title'], ''); self.assertEqual(self.store.read()['languages']['title'], ['fr-FR'])
        self.save(title='Default'); self.assertIn('Ancien titre', self.xmp.read_text(encoding='utf-8'))

    def test_stem_sidecar_reused_but_ambiguous_and_dual_files_rejected(self):
        stem = self.root/'IMG_0001.xmp'; stem.write_text(PACKET, encoding='utf-8')
        self.assertEqual(self.save(title='updated')['sidecar'],stem.name); self.assertFalse(self.xmp.exists())
        bmp(self.root/'IMG_0001.jpg')
        with self.assertRaises(AlbumDataError) as error: self.store.read()
        self.assertEqual(error.exception.status,409)
        self.write_packet()
        with self.assertRaises(AlbumDataError): self.store.read()

    def test_uppercase_xmp_reused(self):
        path = self.root/(self.photo.name+'.XMP'); path.write_text(PACKET,encoding='utf-8')
        result = self.save(title='caps'); self.assertEqual(result['sidecar'], path.name)

    def test_changed_sidecar_and_new_alias_conflict_leave_external_bytes(self):
        prior = self.store.read(); self.write_packet()
        with self.assertRaises(AlbumDataError) as error: self.store.write(prior['revision'], {'title':'lost'})
        self.assertEqual(error.exception.status,409); self.assertEqual(self.xmp.read_text(encoding='utf-8'),PACKET)
        prior=self.store.read();self.xmp.rename(self.root/'IMG_0001.xmp')
        with self.assertRaises(AlbumDataError): self.store.write(prior['revision'], {'title':'lost'})

    def test_atomic_replace_failure_keeps_old_sidecar_and_cleans_temp_lock(self):
        self.write_packet()
        with patch('xmp_store.os.replace', side_effect=PermissionError('read-only')):
            with self.assertRaises(PermissionError): self.save(title='fail')
        self.assertEqual(self.xmp.read_text(encoding='utf-8'),PACKET)
        self.assertFalse(list(self.root.glob('*.tmp')));self.assertFalse((self.root/'.album/.write.lock').exists())

    def test_external_write_during_save_is_detected(self):
        self.write_packet(); revision = self.store.read()['revision']
        with self.assertRaises(AlbumDataError) as error:
            self.store.write(revision, {'title':'my draft'}, lambda:self.xmp.write_text(PACKET.replace('Old title','External'),encoding='utf-8'))
        self.assertEqual(error.exception.status,409); self.assertEqual(self.store.read()['title'],'External')

    def test_existing_lock_is_not_stolen(self):
        (self.root/'.album').mkdir();lock=self.root/'.album/.write.lock';lock.write_text('other')
        with self.assertRaises(AlbumDataError) as error:self.save(title='fail')
        self.assertEqual(error.exception.status,409);self.assertEqual(lock.read_text(),'other')

    def test_corrupt_dtd_deep_and_large_xml_never_overwritten(self):
        for raw in (b'not XML', b'<!DOCTYPE x [<!ENTITY boom "expanded">]><x>&boom;</x>', b'<x>'*65+b'</x>'*65, b' '* (MAX_BYTES+1)):
            self.xmp.write_bytes(raw)
            with self.assertRaises(AlbumDataError): self.store.read()
            with self.assertRaises(AlbumDataError): self.store.write('anything', {'title':'lost'})
            self.assertEqual(self.xmp.read_bytes(),raw)

    def test_unsupported_property_structure_duplicate_and_object_scope_rejected(self):
        cases = [PACKET.replace('<dc:title>','<dc:title rdf:resource="urn:title">'),
                 PACKET.replace('<dc:title>','<dc:title/><dc:title>'),
                 PACKET.replace('<rdf:Bag>','<rdf:Seq>').replace('</rdf:Bag>','</rdf:Seq>'),
                 PACKET.replace('rdf:about=""','rdf:about="urn:other"'),
                 PACKET.replace('xml:lang="fr-FR"','xml:lang="x-default"')]
        for packet in cases:
            self.write_packet(packet)
            with self.assertRaises(AlbumDataError):self.store.read()
            self.assertEqual(self.xmp.read_text(encoding='utf-8'),packet)

    def test_namespace_prefixes_and_abbreviated_properties(self):
        self.write_packet(PACKET.replace('dc:', 'd:').replace('xmlns:dc=', 'xmlns:d=').replace('<d:title><rdf:Alt><rdf:li xml:lang="x-default">Old title</rdf:li><rdf:li xml:lang="fr-FR">Ancien titre</rdf:li></rdf:Alt></d:title>','').replace('xmp:Rating="4"','xmp:Rating="4" d:title="Shorthand"'))
        self.assertEqual(self.store.read()['title'],'Shorthand')
        self.assertEqual(self.save(title='Expanded')['title'],'Expanded')

    def test_linked_sidecar_rejected_before_open(self):
        with patch('xmp_store.linked', side_effect=lambda path:path == self.xmp):
            with self.assertRaises(AlbumDataError): self.store.read()
            with self.assertRaises(AlbumDataError): self.save(title='fail')
        self.assertFalse(self.xmp.exists())

    def test_invalid_inputs_do_not_create_data(self):
        for changes in ({'unknown':1},{'title':'x'*301},{'description':'\x00'}, {'tags':['']},{'tags':['x\ny']},{'tags':'words'},{'title':'\ud800'},{'tags':['x']*101}):
            with self.assertRaises(AlbumDataError):self.store.write(self.store.read()['revision'],changes)
        self.assertFalse(self.xmp.exists());self.assertFalse((self.root/'.album').exists())

    def test_qualified_tag_removal_refused_while_other_fields_editable(self):
        self.write_packet(PACKET.replace('<rdf:li>existing</rdf:li>','<rdf:li other:private="keep">existing</rdf:li>'))
        self.save(title='allowed')
        before=self.xmp.read_bytes()
        with self.assertRaises(AlbumDataError):self.save(tags=[])
        self.assertEqual(self.xmp.read_bytes(),before)

    def test_clear_default_keeps_translations_and_unknown_fields(self):
        self.write_packet();self.save(title='',description='',tags=[])
        result=self.store.read();self.assertEqual(result['title'],'');self.assertEqual(result['tags'],[])
        self.assertIn('Ancien titre',self.xmp.read_text(encoding='utf-8'));self.assertIn('xmp:Rating="4"',self.xmp.read_text(encoding='utf-8'))


class PhotoMetadataTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.base=Path(self.temp.name)
        self.root=self.base/'photos';self.root.mkdir();bmp(self.root/'IMG_0001.bmp');bmp(self.root/'IMG_E0001.bmp')
        self.worker=patch.object(Library,'_metadata_worker');self.worker.start()
        self.library=Library(self.root,self.base/'data',sys.executable);self.library.scan()
        self.item=self.library.photos('','',0,'timeline')['items'][0]

    def tearDown(self):
        self.library.close();self.worker.stop();self.temp.cleanup()

    def test_save_identity_edited_variant_and_restore_after_directory_move(self):
        before={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in self.root.glob('*.bmp')}
        data=self.library.photo_metadata(self.item['id'])
        saved=self.library.photo_metadata(self.item['id'],data['revision'],{'title':'编辑版标题','description':'Story','tags':['亲友']})
        self.assertEqual(saved['sidecar'],'IMG_E0001.bmp.xmp');self.assertFalse((self.root/'IMG_0001.bmp.xmp').exists())
        self.assertEqual(len(list((self.root/'.album/items').glob('*.json'))),1)
        identity=json.loads(next((self.root/'.album/items').glob('*.json')).read_text(encoding='utf-8'));self.assertEqual(len(identity['files']),2)
        self.assertEqual(before,{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in self.root.glob('*.bmp')})
        copied=self.base/'moved';shutil.copytree(self.root,copied)
        other=Library(copied,self.base/'fresh-index',sys.executable)
        try:
            other.scan();item=other.photos('','',0,'timeline')['items'][0]
            self.assertNotEqual(item['id'],self.item['id']);self.assertEqual(other.photo_metadata(item['id'])['title'],'编辑版标题')
        finally:other.close()

    def test_favorite_and_source_removal_preserve_xmp(self):
        data=self.library.photo_metadata(self.item['id']);self.library.photo_metadata(self.item['id'],data['revision'],{'title':'keep'})
        xmp=self.root/'IMG_E0001.bmp.xmp';raw=xmp.read_bytes()
        favorite=self.library.favorite(self.item['id']);self.library.favorite(self.item['id'],True,favorite['revision'])
        self.assertEqual(len(list((self.root/'.album/items').glob('*.json'))),1)
        self.library.remove_source(self.item['source_id']);self.assertEqual(xmp.read_bytes(),raw)

    def test_http_auth_origin_conflict_invalid_payload_and_static_asset(self):
        class Auth:
            def allowed(self,token):return token=='owner'
        server=AlbumServer(('127.0.0.1',0),self.library,Auth(),['127.0.0.1'])
        threading.Thread(target=server.serve_forever,daemon=True).start()
        def request(method='GET',body=None,token='owner',extra=None,path=None):
            conn=http.client.HTTPConnection('127.0.0.1',server.server_port)
            headers={'Authorization':'Bearer '+token,'Content-Type':'application/json'};headers.update(extra or {})
            conn.request(method,BASE+(path or 'api/photo-metadata/'+self.item['id']),json.dumps(body) if body is not None else None,headers)
            response=conn.getresponse();status=response.status;raw=response.read();conn.close();return status,raw
        try:
            self.assertEqual(request(token='other')[0],401);self.assertEqual(request('POST',{},token='other')[0],401)
            status,body=request();self.assertEqual(status,200);revision=json.loads(body)['revision']
            body={'revision':revision,'changes':{'title':'HTTP'}}
            self.assertEqual(request('POST',body,extra={'Origin':'https://other.invalid'})[0],403)
            self.assertEqual(request('POST',body,extra={'Sec-Fetch-Site':'cross-site'})[0],403)
            self.assertEqual(request('POST',{'revision':revision,'changes':{'other':1}})[0],400)
            self.assertEqual(request('POST',body)[0],200);self.assertEqual(request('POST',body)[0],409)
            self.assertEqual(request(path='photo-editor.js')[0],200)
        finally:server.shutdown();server.server_close()


@unittest.skipUnless(os.environ.get('PHOTO_TEST_EXIFTOOL'), 'set PHOTO_TEST_EXIFTOOL for real external roundtrip')
class ExifToolInteropTests(unittest.TestCase):
    setUp = XmpTests.setUp
    tearDown = XmpTests.tearDown
    def exiftool(self, *args):
        tool=Path(os.environ['PHOTO_TEST_EXIFTOOL'])
        command=[str(tool)] if tool.suffix.lower()=='.exe' else [shutil.which('perl'),str(tool)]
        argument_file=self.base/'exiftool-args.txt';argument_file.write_text('\n'.join(args)+'\n',encoding='utf-8')
        env=dict(os.environ,LC_ALL='C',LANG='C')
        run=subprocess.run(command+['-charset','filename=UTF8','-@',str(argument_file)],capture_output=True,encoding='utf-8',errors='strict',env=env,timeout=30)
        self.assertEqual(run.returncode,0,run.stderr+run.stdout)
        return run.stdout

    def test_bidirectional_real_exiftool(self):
        self.exiftool('-XMP-dc:Title-x-default=外部标题','-XMP-dc:Title-fr-FR=Titre externe','-XMP-dc:Description-x-default=外部说明','-XMP-dc:Subject=旅行','-XMP-dc:Subject+=家人,朋友','-XMP-xmp:Rating=4','-XMP-crs:Exposure2012=+0.35',str(self.xmp))
        first=self.store.read();self.assertEqual(first['title'],'外部标题');self.assertEqual(first['tags'],['旅行','家人,朋友'])
        self.store.write(first['revision'],{'title':'Luz 的光 🌄','description':'Luz 说明\n保留换行','tags':['旅行','记忆']})
        values=json.loads(self.exiftool('-j','-G1','-s','-XMP:All',str(self.xmp)))[0]
        self.assertEqual(values['XMP-dc:Title'],'Luz 的光 🌄');self.assertEqual(values['XMP-dc:Title-fr-FR'],'Titre externe')
        self.assertEqual(values['XMP-dc:Description'],'Luz 说明\n保留换行');self.assertEqual(values['XMP-dc:Subject'],['旅行','记忆'])
        self.assertEqual(values['XMP-xmp:Rating'],4);self.assertEqual(float(values['XMP-crs:Exposure2012']),.35)
        prior=self.store.read()
        self.exiftool('-overwrite_original','-XMP-dc:Title-x-default=外部再次修改',str(self.xmp))
        with self.assertRaises(AlbumDataError) as error:self.store.write(prior['revision'],{'title':'old draft'})
        self.assertEqual(error.exception.status,409);self.assertEqual(self.store.read()['title'],'外部再次修改')


if __name__ == '__main__':unittest.main()

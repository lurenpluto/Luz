import concurrent.futures
import contextlib
import http.client
import json
import pathlib
import tempfile
import threading
import unittest
from unittest.mock import patch

from photo_maps import PhotoMaps, MapsError, coordinates
from server import AlbumServer, BASE


class Library:
    def __init__(self, root):
        self.data = root
        self.path = root/'photo.jpg'; self.path.write_bytes(b'original')
        self.state = 'ready'
    def photo_location(self, ident):
        return {'state':self.state, 'latitude':37.7749, 'longitude':-122.4194}
    def photo(self, ident):
        return {}, self.path


class MapTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(); self.root=pathlib.Path(self.temp.name)
        self.library=Library(self.root); self.maps=PhotoMaps(self.library); self.ident='a'*32
    def tearDown(self):
        self.temp.cleanup()
    def enable(self, provider='google', show_map=True):
        return self.maps.settings({'revision':self.maps.settings()['revision'],'provider':provider,'enabled':True,'show_map':show_map,'key':'test-key-for-fixtures'})
    def google(self):
        return {'status':'OK','results':[{'address_components':[
            {'types':['country'],'long_name':'美国'}, {'types':['administrative_area_level_1'],'long_name':'加利福尼亚州'}, {'types':['locality'],'long_name':'旧金山'}]}]}
    def test_disabled_settings_and_pending_gps_never_contact_provider(self):
        with patch.object(self.maps,'_request') as network:
            self.assertEqual(self.maps.details(self.ident),{'state':'disabled'}); self.enable()
            self.library.state='pending'; self.assertEqual(self.maps.details(self.ident)['state'],'pending')
            network.assert_not_called()
    def test_settings_key_is_private_persisted_and_revision_checked(self):
        setting=self.enable(); self.assertNotIn('test-key',json.dumps(setting)); self.assertTrue(setting['key_configured'])
        next_maps=PhotoMaps(self.library); self.assertTrue(next_maps.settings()['enabled'])
        value={k:setting[k] for k in ('revision','provider','enabled','show_map')}; value['key']=None
        self.maps.settings(value); self.assertEqual(json.loads(self.maps.path.read_text())['key'],'test-key-for-fixtures')
        value['revision']='old'
        with self.assertRaises(MapsError) as failure:self.maps.settings(value)
        self.assertEqual(failure.exception.status,409)
        value.update(revision=self.maps.settings()['revision'],key='',enabled=False)
        self.assertFalse(self.maps.settings(value)['key_configured'])
    def test_switch_provider_requires_its_own_key_and_rejects_bad_settings(self):
        setting=self.enable(); value={k:setting[k] for k in ('revision','provider','enabled','show_map')}
        for changes in [{'provider':'amap','key':None},{'provider':'http://localhost','key':'secret'},{'enabled':'yes','key':None},{'key':'has space'}]:
            with self.subTest(changes=changes),self.assertRaises(MapsError):self.maps.settings({**value,**changes})
        self.assertEqual(self.maps.settings()['provider'],'google')
    def test_google_label_same_provider_link_and_no_persisted_address(self):
        self.enable(); before=self.library.path.read_bytes()
        with patch.object(self.maps,'_request',return_value=self.google()) as query:
            value=self.maps.details(self.ident)
        self.assertEqual(value['label'],'美国 · 加利福尼亚州 · 旧金山')
        self.assertTrue(value['link'].startswith('https://www.google.com/maps/')); self.assertNotIn('test-key',json.dumps(value))
        self.assertIn('latlng',query.call_args.args[2]); self.assertEqual(query.call_args.args[2]['language'],'zh-CN')
        self.assertEqual(set(p.name for p in self.root.iterdir()),{'map-settings.json','photo.jpg'})
        self.assertEqual(before,self.library.path.read_bytes())
    def test_city_failure_does_not_remove_map_and_no_map_mode_has_attribution(self):
        self.enable()
        with patch.object(self.maps,'_request',return_value={'status':'REQUEST_DENIED','error_message':'secret_key'}):
            result=self.maps.details(self.ident)
        self.assertEqual(result['state'],'error'); self.assertTrue(result['map_url']);self.assertNotIn('secret_key',str(result))
        self.enable(show_map=False)
        with patch.object(self.maps,'_request',return_value={'status':'ZERO_RESULTS','results':[]}):result=self.maps.details(self.ident)
        self.assertIsNone(result['map_url']); self.assertEqual(result['attribution'],'Google Maps')
    def test_amap_converts_coordinates_and_handles_municipality_empty_city(self):
        self.enable('amap')
        answers=[{'status':'1','locations':'121.48,31.23'},{'status':'1','regeocode':{'addressComponent':{'country':'中国','province':'上海市','city':[]}}}]
        with patch.object(self.maps,'_request',side_effect=answers) as query:result=self.maps.details(self.ident)
        self.assertEqual(result['label'],'中国 · 上海市')
        self.assertEqual(query.call_args_list[0].args[2]['coordsys'],'gps')
        self.assertEqual(query.call_args_list[1].args[2]['location'],'121.480000,31.230000')
    def test_map_ticket_owner_route_bounds_expiry_change_and_single_use(self):
        self.enable()
        with patch.object(self.maps,'_request',return_value=self.google()):result=self.maps.details(self.ident)
        token=result['map_url'].split('=')[1]
        with self.assertRaises(MapsError):self.maps.image('b'*32,token)
        with patch.object(self.maps,'_request',return_value=(b'png','image/png')) as query:
            self.assertEqual(self.maps.image(self.ident,token),(b'png','image/png'));self.assertEqual(query.call_args.args[2]['size'],'400x260')
            with self.assertRaises(MapsError):self.maps.image(self.ident,token)
        with patch.object(self.maps,'_request',return_value=self.google()):result=self.maps.details(self.ident)
        self.library.path.write_bytes(b'changed')
        with patch.object(self.maps,'_request') as query,self.assertRaises(MapsError):self.maps.image(self.ident,result['map_url'].split('=')[1])
        query.assert_not_called()
    def test_disabling_invalidates_outstanding_map_ticket(self):
        self.enable()
        with patch.object(self.maps,'_request',return_value=self.google()):result=self.maps.details(self.ident)
        s=self.maps.settings(); self.maps.settings({k:s[k] for k in ('revision','provider','show_map')}|{'enabled':False,'key':None})
        with patch.object(self.maps,'_request') as network,self.assertRaises(MapsError):self.maps.image(self.ident,result['map_url'].split('=')[1])
        network.assert_not_called()
    def test_http_key_redaction_auth_origin_and_head_do_not_query(self):
        class Auth:
            def allowed(self, token):return token=='owner'
        server=AlbumServer(('127.0.0.1',0),self.library,Auth(),['127.0.0.1'])
        threading.Thread(target=server.serve_forever,daemon=True).start()
        def request(path,method='GET',body=None,token='owner',origin=None):
            conn=http.client.HTTPConnection('127.0.0.1',server.server_port,timeout=5)
            headers={'Authorization':'Bearer '+token,'Content-Type':'application/json'}
            if origin:headers['Origin']=origin
            conn.request(method,BASE+'api/'+path,json.dumps(body) if body is not None else None,headers)
            response=conn.getresponse();status=response.status;data=response.read();conn.close();return status,data
        try:
            with patch.object(server.maps,'_request') as network:
                for route in ['map-settings','photo-place/'+self.ident,'photo-map/'+self.ident+'?ticket=test']:
                    self.assertEqual(request(route,token='guest')[0],401)
                self.assertEqual(request('photo-place/'+self.ident,'HEAD')[0],405)
                s=json.loads(request('map-settings')[1]);body={k:s[k] for k in ('revision','provider','show_map')}|{'enabled':True,'key':'test-key-for-fixtures'}
                self.assertEqual(request('map-settings','POST',body,origin='https://evil.example')[0],403)
                status,data=request('map-settings','POST',body);self.assertEqual(status,200);self.assertNotIn(b'test-key',data)
                network.assert_not_called()
        finally:server.shutdown();server.server_close()
    def test_network_size_type_redirect_errors_and_key_not_in_messages(self):
        self.enable(); revision=self.maps.settings()['revision']
        with patch('photo_maps.http.client.HTTPSConnection') as factory:
            response=factory.return_value.getresponse.return_value;response.status=302;response.read.return_value=b'redirect secret'
            with self.assertRaises(MapsError) as failure:self.maps._request('maps.googleapis.com','/maps/api/geocode/json',{'key':'secret'},revision)
            self.assertNotIn('secret',str(failure.exception));factory.return_value.close.assert_called_once()
            response.status=200;response.read.return_value=b'<html>secret</html>';response.getheader.return_value='text/html'
            with self.assertRaises(MapsError):self.maps._request('maps.googleapis.com','/maps/api/staticmap',{},revision,True)
        with self.assertRaises(MapsError):self.maps._request('localhost','/',{},revision)
    def test_concurrent_same_coordinate_queries_share_only_inflight_result(self):
        self.enable();entered=threading.Event();release=threading.Event()
        def query(*args):entered.set();release.wait(3);return self.google()
        with patch.object(self.maps,'_request',side_effect=query) as network,concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            first=pool.submit(self.maps.details,self.ident);self.assertTrue(entered.wait(2))
            second=pool.submit(self.maps.details,self.ident)
            import time
            time.sleep(.05);release.set()
            self.assertEqual(first.result()['label'],second.result()['label']);self.assertEqual(network.call_count,1)
            self.maps.details(self.ident);self.assertEqual(network.call_count,2)
        self.assertFalse(self.maps.inflight)

    def test_rate_limit_and_finite_coordinates(self):
        self.enable();revision=self.maps.settings()['revision']
        import time
        self.maps.calls.extend([time.monotonic()]*60)
        with patch('photo_maps.http.client.HTTPSConnection') as network,self.assertRaises(MapsError) as failure:self.maps._request('maps.googleapis.com','/',{},revision)
        self.assertEqual(failure.exception.status,429);network.assert_not_called()
        for lat,lon in [(True,1),(float('nan'),1),(1,181),(-91,1)]:
            with self.assertRaises(MapsError):coordinates(lat,lon)


if __name__=='__main__':unittest.main()

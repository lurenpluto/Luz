import collections
import concurrent.futures
import hashlib
import http.client
import json
import math
import os
import re
import secrets
import threading
import time
from urllib.parse import urlencode


class MapsError(ValueError):
    def __init__(self, message, status=502):
        super().__init__(message)
        self.status = status


def coordinates(latitude, longitude):
    if any(type(value) not in (int, float) or not math.isfinite(value) or abs(value) > limit
           for value, limit in [(latitude, 90), (longitude, 180)]):
        raise MapsError('照片坐标无效', 422)
    return f'{latitude:.6f}', f'{longitude:.6f}'


def place_label(parts):
    return ' · '.join(dict.fromkeys(value.strip()[:120] for value in parts if isinstance(value, str) and value.strip()))


class PhotoMaps:
    def __init__(self, library):
        self.library = library
        self.path = library.data / 'map-settings.json'
        self.lock = threading.RLock()
        self.slots = threading.BoundedSemaphore(2)
        self.calls = collections.deque()
        self.inflight = {}
        self.tickets = collections.OrderedDict()

    def _config(self):
        default = {'provider': 'google', 'enabled': False, 'show_map': True, 'key': ''}
        if not self.path.exists():
            return default, 'missing'
        try:
            if self.path.is_symlink() or self.path.stat().st_size > 4096:
                raise ValueError()
            raw = self.path.read_bytes()
            value = json.loads(raw)
            if not isinstance(value, dict) or set(value) != set(default) or value['provider'] not in ('google', 'amap') or any(type(value[k]) is not bool for k in ('enabled', 'show_map')) or not isinstance(value['key'], str):
                raise ValueError()
            return value, hashlib.sha256(raw).hexdigest()
        except (ValueError, OSError):
            raise MapsError('地图设置文件不可读，请检查后台配置', 503) from None

    def settings(self, changes=None):
        with self.lock:
            config, revision = self._config()
            if changes is not None:
                if set(changes) != {'revision', 'provider', 'enabled', 'show_map', 'key'}:
                    raise MapsError('地图设置字段不正确', 400)
                if changes['revision'] != revision:
                    raise MapsError('地图设置已被更新，请重新读取后再保存', 409)
                if changes['provider'] not in ('google', 'amap') or any(type(changes[k]) is not bool for k in ('enabled', 'show_map')):
                    raise MapsError('请选择有效的地图服务与开关', 400)
                key = changes['key']
                if key is None:
                    key = config['key'] if changes['provider'] == config['provider'] else ''
                if not isinstance(key, str) or key and not re.fullmatch(r'[A-Za-z0-9_-]{8,256}', key):
                    raise MapsError('API Key 格式不正确', 400)
                if changes['enabled'] and not key:
                    raise MapsError('启用前请填写所选服务的 API Key', 400)
                config = {k: changes[k] for k in ('provider', 'enabled', 'show_map')}
                config['key'] = key
                temp = self.path.with_name('.map-settings-' + secrets.token_hex(12))
                try:
                    with os.fdopen(os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'w', encoding='utf-8') as stream:
                        json.dump(config, stream, ensure_ascii=False)
                        stream.flush(); os.fsync(stream.fileno())
                    os.replace(temp, self.path)
                finally:
                    temp.unlink(missing_ok=True)
                self.tickets.clear()
                config, revision = self._config()
            return {**{k: config[k] for k in ('provider', 'enabled', 'show_map')}, 'key_configured': bool(config['key']), 'revision': revision}

    def _current(self, revision):
        config, actual = self._config()
        if actual != revision or not config['enabled'] or not config['key']:
            raise MapsError('地图设置已改变，请重新打开照片详情', 409)
        return config

    def _request(self, host, path, params, revision, image=False):
        if host not in ('maps.googleapis.com', 'restapi.amap.com'):
            raise MapsError('不支持的地图服务', 400)
        if not self.slots.acquire(blocking=False):
            raise MapsError('位置服务正在处理其他请求，请稍后重试', 429)
        connection = None
        try:
            with self.lock:
                self._current(revision)
                now = time.monotonic()
                while self.calls and now - self.calls[0] >= 60:
                    self.calls.popleft()
                if len(self.calls) >= 60 or sum(now - stamp < 1 for stamp in self.calls) >= 3:
                    raise MapsError('查询过于频繁，请稍后重试', 429)
                self.calls.append(now)
            connection = http.client.HTTPSConnection(host, timeout=8)
            connection.request('GET', path + '?' + urlencode(params), headers={'Accept': 'image/png,image/jpeg' if image else 'application/json'})
            response = connection.getresponse()
            maximum = 2 * 1024 * 1024 if image else 256 * 1024
            body = response.read(maximum + 1)
            if response.status == 429:
                raise MapsError('地图服务额度或频率受限，请检查服务商控制台', 429)
            if response.status in (401, 403):
                raise MapsError('地图服务拒绝访问，请检查 Key、API 启用状态和结算设置')
            if response.status != 200 or len(body) > maximum:
                raise MapsError('地图服务暂不可用，请稍后重试')
            with self.lock:
                self._current(revision)
            if image:
                kind = response.getheader('Content-Type', '').split(';')[0].lower()
                if kind == 'image/png' and body.startswith(b'\x89PNG\r\n\x1a\n') or kind == 'image/jpeg' and body.startswith(b'\xff\xd8\xff'):
                    return body, kind
                raise MapsError('地图未能生成，请检查静态地图 API 的权限和额度')
            result = json.loads(body)
            if not isinstance(result, dict):
                raise MapsError('地图服务返回了无效结果')
            return result
        except MapsError:
            raise
        except (OSError, ValueError, http.client.HTTPException):
            raise MapsError('连接地图服务失败，请检查宿主机网络后重试') from None
        finally:
            if connection:
                connection.close()
            self.slots.release()

    def _json(self, host, path, params, revision):
        key = (host, path, urlencode(params), revision)
        with self.lock:
            future = self.inflight.get(key)
            leader = future is None
            if leader:
                future = self.inflight[key] = concurrent.futures.Future()
        if not leader:
            try:
                return future.result(timeout=20)
            except TimeoutError:
                raise MapsError('位置服务仍在查询，请稍后重试') from None
        try:
            result = self._request(host, path, params, revision)
            future.set_result(result)
            return result
        except Exception as error:
            future.set_exception(error)
            raise
        finally:
            with self.lock:
                self.inflight.pop(key, None)

    def details(self, ident):
        with self.lock:
            config, revision = self._config()
        if not config['enabled'] or not config['key']:
            return {'state': 'disabled'}
        location = self.library.photo_location(ident)
        if location['state'] != 'ready':
            return {'state': location['state']}
        lat, lon = coordinates(location['latitude'], location['longitude'])
        _, photo = self.library.photo(ident)
        stat = photo.stat()
        provider, key = config['provider'], config['key']
        label, error = '', ''
        if provider == 'amap':
            converted = self._json('restapi.amap.com', '/v3/assistant/coordinate/convert', {'key': key, 'locations': lon + ',' + lat, 'coordsys': 'gps'}, revision)
            if converted.get('status') != '1':
                raise MapsError('高德坐标转换失败，请检查 Key、额度和服务适用范围')
            try:
                converted_lon, converted_lat = map(float, converted['locations'].split(','))
                lat, lon = coordinates(converted_lat, converted_lon)
            except (KeyError, TypeError, ValueError):
                raise MapsError('高德返回的坐标无效') from None
        try:
            if provider == 'google':
                result = self._json('maps.googleapis.com', '/maps/api/geocode/json', {'key': key, 'latlng': lat + ',' + lon, 'language': 'zh-CN'}, revision)
                if result.get('status') not in ('OK', 'ZERO_RESULTS'):
                    raise MapsError('Google 城市查询失败，请检查 Geocoding API、Key、结算和额度')
                parts = {}
                for entry in result.get('results', []):
                    for component in entry.get('address_components', []):
                        for kind in component.get('types', []):
                            parts.setdefault(kind, component.get('long_name'))
                label = place_label([parts.get('country'), parts.get('administrative_area_level_1'), parts.get('locality') or parts.get('postal_town') or parts.get('administrative_area_level_2')])
            else:
                result = self._json('restapi.amap.com', '/v3/geocode/regeo', {'key': key, 'location': lon + ',' + lat, 'extensions': 'base', 'radius': 100}, revision)
                if result.get('status') != '1':
                    raise MapsError('高德城市查询失败，请检查 Key、额度和服务适用范围')
                parts = result.get('regeocode', {}).get('addressComponent', {})
                label = place_label([parts.get('country'), parts.get('province'), parts.get('city')])
        except MapsError as failure:
            if failure.status == 409:
                raise
            error = str(failure)
        except (ValueError, TypeError, AttributeError):
            error = '地图服务返回的位置名称格式不正确'
        link = ('https://www.google.com/maps/search/?' + urlencode({'api': 1, 'query': lat + ',' + lon}) if provider == 'google'
                else 'https://uri.amap.com/marker?' + urlencode({'position': lon + ',' + lat, 'name': '拍摄位置', 'coordinate': 'gaode', 'callnative': 0}))
        with self.lock:
            self._current(revision)
            now = time.monotonic()
            self.tickets = collections.OrderedDict((token, record) for token, record in self.tickets.items() if record['expires'] > now)
            while len(self.tickets) >= 64:
                self.tickets.popitem(last=False)
            token = secrets.token_hex(24)
            if config['show_map']:
                self.tickets[token] = {'id': ident, 'revision': revision, 'latitude': lat, 'longitude': lon, 'expires': now + 180, 'signature': (stat.st_size, stat.st_mtime_ns)}
        return {'state': 'error' if error else 'ready', 'provider': provider, 'label': label, 'error': error,
                'attribution': 'Google Maps' if provider == 'google' else '高德地图', 'link': link,
                'map_url': '/photo-album/api/photo-map/' + ident + '?ticket=' + token if config['show_map'] else None}

    def image(self, ident, token):
        with self.lock:
            record = self.tickets.get(token)
            if not record or record['id'] != ident or record['expires'] <= time.monotonic():
                raise MapsError('地图请求已过期，请重新读取位置', 410)
            self.tickets.pop(token)
            config = self._current(record['revision'])
        _, photo = self.library.photo(ident)
        stat = photo.stat()
        if (stat.st_size, stat.st_mtime_ns) != record['signature']:
            raise MapsError('照片已改变，请重新读取位置', 409)
        lat, lon, key = record['latitude'], record['longitude'], config['key']
        if config['provider'] == 'google':
            return self._request('maps.googleapis.com', '/maps/api/staticmap', {'key': key, 'center': lat + ',' + lon, 'zoom': 14, 'size': '400x260', 'scale': 2, 'maptype': 'roadmap', 'language': 'zh-CN', 'markers': 'color:red|' + lat + ',' + lon}, record['revision'], image=True)
        return self._request('restapi.amap.com', '/v3/staticmap', {'key': key, 'location': lon + ',' + lat, 'zoom': 14, 'size': '400*260', 'markers': 'mid,0xFF0000,A:' + lon + ',' + lat}, record['revision'], image=True)

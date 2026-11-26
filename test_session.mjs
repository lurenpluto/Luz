import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {test} from 'node:test';
import vm from 'node:vm';

const source = readFileSync(new URL('web/app.js', import.meta.url), 'utf8').split('\nfunction message(')[0];
function client(fetch) {
  const context = vm.createContext({fetch, IntersectionObserver: class {}});
  vm.runInContext(source, context);
  return context.api;
}
const response = (status, body = {}) => ({status, ok: status >= 200 && status < 300, json: async () => body});

test('valid session fetches photos without refreshing', async () => {
  const calls = [];
  const api = client(async (url, options) => { calls.push([url, options]); return response(200, {total: 12}); });
  assert.equal((await api('photos')).total, 12);
  assert.equal(calls.length, 1);
  assert.equal(calls[0][1].credentials, 'same-origin');
});

test('expired session refreshes the same origin and retries once', async () => {
  const calls = [];
  const api = client(async (url, options) => {
    calls.push(url);
    if (url === '/sso_refresh') {
      assert.equal(options.method, 'POST');
      assert.equal(options.credentials, 'same-origin');
      return response(200);
    }
    return calls.length === 1 ? response(401) : response(200, {total: 12});
  });
  assert.equal((await api('photos')).total, 12);
  assert.deepEqual(calls, ['/photo-album/api/photos', '/sso_refresh', '/photo-album/api/photos']);
});

test('missing refresh session keeps the login destination', async () => {
  let calls = 0;
  const api = client(async () => { calls++; return response(401, {login_url: 'https://sys.test/login'}); });
  await assert.rejects(api('photos'), (error) => error.login === 'https://sys.test/login');
  assert.equal(calls, 2);
});

test('concurrent unauthorized requests share one refresh', async () => {
  let refreshed = false;
  let refreshes = 0;
  let finish;
  const gate = new Promise((resolve) => { finish = resolve; });
  const api = client(async (url) => {
    if (url === '/sso_refresh') { refreshes++; await gate; refreshed = true; return response(200); }
    return response(refreshed ? 200 : 401);
  });
  const requests = [api('photos'), api('albums')];
  await new Promise(setImmediate);
  assert.equal(refreshes, 1);
  finish();
  await Promise.all(requests);
});

test('refresh cannot turn a denied account into an endless retry', async () => {
  let calls = 0;
  const api = client(async (url) => { calls++; return response(url === '/sso_refresh' ? 200 : 401); });
  await assert.rejects(api('photos'), (error) => error.login === true);
  assert.equal(calls, 3);
});

test('network errors during refresh keep the login response', async () => {
  const api = client(async (url) => {
    if (url === '/sso_refresh') throw new Error('offline');
    return response(401, {login_url: 'https://sys.test/login'});
  });
  await assert.rejects(api('photos'), (error) => error.login === 'https://sys.test/login');
});

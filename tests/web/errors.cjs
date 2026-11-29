const {context, vm} = require('./harness.cjs');

async function errorCases() {
  await vm.runInContext(`(async () => {
    window.IntHubI18n.setLanguage('zh-CN');
    const savedConfig = state.config;
    const savedTimeout = window.setTimeout;
    state.config = {authRequired: false};
    // fetchJson needs these from the browser.
    const browser = {AbortController: class { constructor() { this.signal = {}; } abort() {} }, setTimeout: () => 0, clearTimeout: () => {}};
    const had = Object.fromEntries(Object.keys(browser).map((name) => [name, globalThis[name]]));
    Object.assign(globalThis, browser);
    const answer = (status, body) => { globalThis.fetch = async () => ({ok: status < 400, status, json: async () => body}); };
    const failure = async () => { try { await fetchJson('/api/v1/projects'); } catch (error) { return error; } };

    // A failure on IntHub's side names the ID to quote, and stays long enough to copy it.
    answer(500, {ok: false, requestId: 'req_0123456789abcdef', error: {code: 'INTERNAL_ERROR', message: 'Unhandled server error.'}});
    const broken = await failure();
    assert.equal(broken.message, '无法加载数据，请重试。 错误编号：req_0123456789abcdef');
    assert.equal(broken.requestId, 'req_0123456789abcdef');
    assert.equal(broken.code, 'INTERNAL_ERROR');
    const holds = [];
    window.setTimeout = (_, ms) => { holds.push(ms); };
    setStatus(broken.message, true);
    setStatus('无法加载数据，请重试。', true);
    setStatus('已复制');
    assert.deepEqual(holds, [20000, 6000, 2600]);

    // A refusal says what to do. It keeps the ID without showing it.
    answer(404, {ok: false, requestId: 'req_fedcba9876543210', error: {code: 'OBJECT_NOT_FOUND', message: 'gone'}});
    const missing = await failure();
    assert.equal(missing.message, '对象已不存在。');
    assert.equal(missing.requestId, 'req_fedcba9876543210');

    // A rate limit says how long to wait; an older hub names no time.
    answer(429, {ok: false, requestId: 'req_0123456789abcdef', error: {code: 'RATE_LIMITED', message: 'x', details: {retry_after: 42}}});
    assert.equal((await failure()).message, '请求太频繁，请在 42 秒后重试。');
    answer(429, {ok: false, error: {code: 'RATE_LIMITED', message: 'x', details: {}}});
    assert.equal((await failure()).message, '请求太频繁，请稍后重试。');

    // An older hub sends no ID.
    answer(500, {ok: false, error: {code: 'INTERNAL_ERROR', message: 'x'}});
    const old = await failure();
    assert.equal(old.message, '无法加载数据，请重试。');
    assert.equal(old.requestId, '');

    delete globalThis.fetch;
    for (const [name, value] of Object.entries(had)) { if (value === undefined) delete globalThis[name]; else globalThis[name] = value; }
    window.setTimeout = savedTimeout;
    state.config = savedConfig;
  })()`, context);
  console.log('Error ID in failures, hold time, rate limit wait and older hub tests passed.');
}

module.exports = errorCases;

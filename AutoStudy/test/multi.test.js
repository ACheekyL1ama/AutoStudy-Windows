const assert = require('node:assert/strict');
const { test } = require('node:test');
const { once } = require('node:events');
const { createApp } = require('../server');

async function panel(t, spawn) {
    const server = createApp({ openBrowserSession: spawn }).listen(0, '127.0.0.1');
    await once(server, 'listening');
    t.after(() => server.close());
    const origin = 'http://127.0.0.1:' + server.address().port;
    let cookie = '';
    return async (path, body, status = 200, alien = false) => {
        const response = await fetch(origin + '/api/' + path, {
            method: body === undefined ? 'GET' : 'POST',
            headers: { Origin: origin, Cookie: alien ? '' : cookie, 'Content-Type': 'application/json' },
            body: JSON.stringify(body)
        });
        const data = await response.json();
        assert.equal(response.status, status, path + ' ' + JSON.stringify(data));
        if (response.headers.has('set-cookie')) cookie = response.headers.get('set-cookie').split(';')[0];
        return data;
    };
}

function browser(name) {
    return {
        closed: false,
        async show() { this.shows = (this.shows || 0) + 1; },
        async close() { this.closed = true; },
        async listCourses() {
            return [{ name, courseid: '12', clazzid: '34', personid: '56', link: 'https://mooc1.chaoxing.com/' }];
        },
        async runCourse(course, options, job) {
            assert.equal(course.name, name);
            this.options = options;
            job.chapter = name + '第一节';
            return new Promise((resolve, reject) => {
                options.signal.addEventListener('abort', resolve, { once: true });
                this.fail = reject;
                this.finish = resolve;
            });
        }
    };
}

test('two accounts can run concurrently, keep separate courses, options and stop signals', async t => {
    const a = browser('课程 A'), b = browser('课程 B');
    const windows = [a, b];
    const request = await panel(t, () => windows.shift());
    const account = async () => (await request('accounts', {}, 201)).account;
    const first = await account();
    const A = 'accounts/' + first.id + '/';
    const aKey = (await request(A + 'courses', {})).courses[0].key;
    await request(A + 'job', { key: aKey, submitQuiz: true }, 202);
    const second = await account();
    const B = 'accounts/' + second.id + '/';
    assert.notEqual(first.id, second.id);
    const bKey = (await request(B + 'courses', {})).courses[0].key;
    assert.notEqual(aKey, bKey, 'identical course IDs must still be scoped');
    await request(B + 'job', { key: aKey }, 400);
    await request(B + 'job', { key: bKey }, 202);
    await request(B + 'job', { key: bKey }, 409);
    await request(A + 'logout', {}, 409);
    await request('stop', {}, 409);
    await request(B + 'show-browser', {});
    await request(A + 'rename', { label: '我的账号' });
    assert.equal(a.shows, 1);
    assert.equal(b.shows, 2);
    assert.equal(a.options.submitQuiz, true);
    assert.equal(b.options.submitQuiz, false);
    const { accounts } = await request('accounts');
    assert.deepEqual(accounts.map(x => x.job.state), ['running', 'running']);
    assert.deepEqual(accounts.map(x => x.job.chapter), ['课程 A第一节', '课程 B第一节']);
    assert.deepEqual(accounts.map(x => x.label), ['我的账号', '账号 2']);
    assert.deepEqual((await request('accounts', undefined, 200, true)).accounts, []);
    await request(A + 'stop', {}, 401, true);
    await request('accounts', {}, 409, true);
    assert.equal(a.options.signal.aborted, false);
    await request(A + 'stop', {});
    assert.equal(a.options.signal.aborted, true);
    assert.equal(b.options.signal.aborted, false);
    assert.equal((await request(A + 'job')).job.state, 'stopped');
    await request(A + 'logout', {});
    assert.equal(a.closed, true);
    assert.equal(b.closed, false);
    await request(A + 'job', undefined, 404);
    assert.equal((await request(B + 'job')).job.state, 'running');
    b.finish();
    assert.equal((await request(B + 'job')).job.state, 'finished');
    await request(B + 'logout', {});
    assert.deepEqual((await request('accounts')).accounts, []);
});

test('one failed login, a closed window or a job error do not stop the other account', async t => {
    const a = browser('A'), failed = browser('failed'), b = browser('B');
    failed.show = async () => { throw new Error('登录窗口未能打开'); };
    const windows = [a, failed, b];
    const request = await panel(t, () => windows.shift());
    async function add() {
        const { account } = await request('accounts', {}, 201);
        const scope = 'accounts/' + account.id + '/';
        const { courses } = await request(scope + 'courses', {});
        await request(scope + 'job', { key: courses[0].key }, 202);
        return scope;
    }
    const A = await add();
    await request('accounts', {}, 502);
    assert.equal(failed.closed, true);
    const B = await add();
    a.fail(new Error('当前窗口需要重新登录'));
    assert.equal((await request(A + 'job')).job.state, 'failed');
    a.closed = true;
    const rows = (await request('accounts')).accounts;
    assert.equal(rows[0].connected, false);
    assert.equal(rows[1].job.state, 'running');
    await request(A + 'logout', {});
    assert.equal((await request(B + 'job')).job.state, 'running');
    assert.equal(b.options.signal.aborted, false);
    b.finish();
});

test('a pending course read only locks that account and a lost connection can be removed', async t => {
    const slow = browser('slow'), ready = browser('ready');
    const windows = [slow, ready];
    const request = await panel(t, () => windows.shift());
    const A = 'accounts/' + (await request('accounts', {}, 201)).account.id + '/';
    const B = 'accounts/' + (await request('accounts', {}, 201)).account.id + '/';
    const waiting = Promise.withResolvers();
    const reading = Promise.withResolvers();
    slow.listCourses = async () => { waiting.resolve(); return reading.promise; };
    const load = request(A + 'courses', {});
    await waiting.promise;
    await request(A + 'logout', {}, 409);
    assert.equal((await request(B + 'courses', {})).courses[0].name, 'ready');
    reading.resolve([]);
    await load;
    slow.closed = true;
    await request(A + 'logout', {});
    assert.equal(ready.closed, false);
});

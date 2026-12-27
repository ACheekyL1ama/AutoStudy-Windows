const assert = require('node:assert/strict');
const { once } = require('node:events');
const { setTimeout: delay } = require('node:timers/promises');
const { test } = require('node:test');
const { createApp } = require('../server');

test('one official browser is reused for sign-in, course loading, playback and disconnect', async t => {
    let runs = 0;
    let opens = 0;
    let shows = 0;
    const browser = {
        closed: false,
        async show() { shows++; },
        async close() { this.closed = true; },
        async listCourses() {
            return [{
                name: '本地测试课程', courseid: '1', clazzid: '2', personid: '3',
                link: 'https://mooc1-1.chaoxing.com/mycourse/stu?courseid=1'
            }];
        },
        async runCourse(course, options, job) {
            assert.equal(course.courseid, '1');
            assert.equal(options.fillQuiz, true);
            assert.equal(options.submitQuiz, true);
            assert.equal(options.cookie, undefined);
            runs++;
            Object.assign(job, {
                chapter: '第一节', phase: '学习通已确认视频任务完成', chapters: 1, found: 1,
                scanned: 1, confirmed: 1, duration: 120, position: 120
            });
        }
    };
    const server = createApp({ openBrowserSession: () => { opens++; return browser; } }).listen(0, '127.0.0.1');
    await once(server, 'listening');
    t.after(() => server.close());
    const origin = 'http://127.0.0.1:' + server.address().port;
    const post = (route, body, cookie, site = origin) => fetch(origin + route, {
        method: 'POST', headers: { Origin: site, Cookie: cookie || '', 'Content-Type': 'application/json' },
        body: JSON.stringify(body)
    });
    assert.equal((await fetch(origin + '/api/courses')).status, 401);
    assert.equal((await post('/api/login', {}, '', 'https://example.invalid')).status, 403);
    assert.equal(opens, 0);
    const auth = await post('/api/login', {});
    assert.deepEqual(await auth.json(), { signedIn: true });
    const setCookie = auth.headers.get('set-cookie');
    assert.match(setCookie, /^autostudy_local=[a-f0-9]{64}; Path=\/; HttpOnly; SameSite=Strict$/);
    const cookie = setCookie.split(';')[0];
    assert.equal((await post('/api/login', {})).status, 409);
    assert.equal((await post('/api/show-browser', {}, cookie)).status, 200);
    assert.equal(opens, 1);
    assert.equal(shows, 2);
    const read = route => fetch(origin + route, { headers: { Cookie: cookie } }).then(res => res.json());
    const { courses } = await read('/api/courses');
    assert.equal(courses.length, 1);
    assert.equal(courses[0].name, '本地测试课程');
    assert.equal(courses[0].link, 'https://mooc1-1.chaoxing.com/mycourse/stu?courseid=1');
    assert.equal((await post('/api/job', { key: 'unknown' }, cookie)).status, 400);
    assert.equal((await post('/api/job', { key: courses[0].key, fillQuiz: true, submitQuiz: true }, cookie)).status, 202);
    let job;
    for (let i = 0; i < 50; i++) {
        ({ job } = await read('/api/job'));
        if (job.state !== 'running') break;
        await delay(75);
    }
    assert.equal(job.state, 'finished', job.error);
    assert.equal(job.scanned, 1);
    assert.equal(job.confirmed, 1);
    assert.equal(job.unconfirmed, 0);
    assert.equal(job.found, 1);
    assert.equal(job.chapter, '第一节');
    assert.equal(job.courseUrl, courses[0].link);
    assert.equal(job.position, 120);
    assert.equal(runs, 1);
    assert.equal((await post('/api/logout', {}, cookie)).status, 200);
    assert.equal(browser.closed, true);
    assert.deepEqual(await read('/api/session'), { signedIn: false });
});

const http = require('node:http');
const { createHash, randomBytes } = require('node:crypto');
const { execFile } = require('node:child_process');
const { readFileSync } = require('node:fs');
const path = require('node:path');
const openBrowserSession = require('./modules/chaoxing/api/browserPlayback');

const host = '127.0.0.1';
const ports = [3001, 3002];
const appId = 'autostudy-chaoxing-local';
const staticFiles = new Map([
    ['/', ['index.html', 'text/html']],
    ['/app.js', ['app.js', 'text/javascript']],
    ['/style.css', ['style.css', 'text/css']]
].map(([url, [name, type]]) => [url, [readFileSync(path.join(__dirname, 'public', name)), type]]));

async function readJson(req) {
    if (req.headers['content-type'] !== 'application/json') throw new Error('请求格式无效。');
    let size = 0;
    const chunks = [];
    for await (const chunk of req) {
        size += chunk.length;
        if (size > 4096) throw new Error('请求太长。');
        chunks.push(chunk);
    }
    return JSON.parse(Buffer.concat(chunks).toString('utf8'));
}

function createApp(services = { openBrowserSession }) {
    const accounts = new Map();
    let owner = null;
    let opening = false;
    let number = 0;
    let closing = false;

    function snapshot(account) {
        const { id, label, browser, busy, courses, job } = account;
        const { courseUrl, chapterUrl, ...progress } = job || {};
        return {
            id, label, connected: !browser.closed, busy,
            courses: courses.map(({ key, name }) => ({ key, name: name.trim() })),
            job: job ? progress : null
        };
    }

    async function exclusive(account, operation) {
        if (account.busy || account.controller) throw new RequestError(409, '请等待这个账号的当前操作结束。');
        account.busy = true;
        try {
            return await operation();
        } finally {
            account.busy = false;
        }
    }

    class RequestError extends Error {
        constructor(status, text) { super(text); this.status = status; }
    }

    const server = http.createServer(async (req, res) => {
        const send = (code, data) => {
            res.writeHead(code, { 'Content-Type': 'application/json; charset=utf-8' });
            res.end(JSON.stringify(data));
        };
        res.setHeader('Cache-Control', 'no-store');
        res.setHeader('X-Content-Type-Options', 'nosniff');
        res.setHeader('Referrer-Policy', 'no-referrer');
        res.setHeader('Content-Security-Policy', "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'");
        const expectedHost = host + ':' + req.socket.localPort;
        const method = req.method;
        const url = req.url;
        if (req.headers.host !== expectedHost ||
            (method === 'POST' && req.headers.origin !== 'http://' + expectedHost)) {
            return send(403, { error: '请从本机 AutoStudy 页面操作。' });
        }
        if (method === 'GET' && staticFiles.has(url)) {
            const [contents, type] = staticFiles.get(url);
            res.writeHead(200, { 'Content-Type': type + '; charset=utf-8' });
            return res.end(contents);
        }
        if (method === 'GET' && url === '/health') return send(200, { app: appId, multiAccount: true });
        // Cookies are shared across localhost ports. Keep the old control panel isolated.
        const cookieName = req.socket.localPort === 3002 ? 'autostudy_local_3002' : 'autostudy_local';
        const cookie = token => cookieName + '=' + token + '; Path=/; HttpOnly; SameSite=Strict';
        const id = req.headers.cookie?.split(/;\s*/).find(x => x.startsWith(cookieName + '='))?.slice(cookieName.length + 1);
        const ownsPanel = () => Boolean(owner && id === owner);
        const connected = () => [...accounts.values()].some(a => !a.browser.closed);
        if (method === 'GET' && url === '/api/session') return send(200, { signedIn: ownsPanel() && connected() });
        if (method === 'GET' && url === '/api/accounts') {
            return send(200, { accounts: ownsPanel() ? [...accounts.values()].map(snapshot) : [] });
        }

        try {
            if (method === 'POST' && (url === '/api/accounts' || url === '/api/login')) {
                if (opening) return send(409, { error: '正在打开学习通窗口，请稍候。' });
                if (!ownsPanel() && connected()) {
                    return send(409, { error: '请回到已连接的本机控制台添加账号。' });
                }
                if (!ownsPanel()) {
                    accounts.clear();
                    owner = null;
                }
                if (url === '/api/login' && connected()) {
                    if (accounts.size !== 1) return send(409, { error: '请在控制台选择具体账号。' });
                    const current = accounts.values().next().value;
                    await exclusive(current, () => current.browser.show());
                    return send(200, { signedIn: true });
                }
                opening = true;
                try {
                    const browser = services.openBrowserSession();
                    try {
                        await browser.show();
                        if (closing || res.destroyed || browser.closed) throw new Error('登录窗口已关闭，请重新添加账号。');
                    } catch (error) {
                        await browser.close();
                        throw error;
                    }
                    owner ??= randomBytes(32).toString('hex');
                    const account = {
                        id: randomBytes(16).toString('hex'), label: '账号 ' + (++number), browser,
                        courses: [], job: null, controller: null, busy: false
                    };
                    accounts.set(account.id, account);
                    res.setHeader('Set-Cookie', cookie(owner));
                    return url === '/api/login' ? send(200, { signedIn: true }) : send(201, { account: snapshot(account) });
                } finally {
                    opening = false;
                }
            }

            if (!ownsPanel()) return send(401, { error: '请先在这个控制台添加学习通账号。' });
            const scoped = url.match(/^\/api\/accounts\/([a-f0-9]{32})\/(courses|show-browser|job|stop|logout|rename)$/);
            const legacy = url.match(/^\/api\/(courses|show-browser|job|stop|logout)$/);
            if (!scoped && !legacy) return send(404, { error: '页面不存在。' });
            if (legacy && accounts.size !== 1) return send(409, { error: '请在控制台选择具体账号。' });
            const account = scoped ? accounts.get(scoped[1]) : accounts.values().next().value;
            if (!account) return send(404, { error: '这个账号已移除。' });
            const action = scoped ? scoped[2] : legacy[1];
            if (method === 'GET' && action === 'job') return send(200, { job: account.job });
            if (method === 'POST' && action === 'stop') {
                account.controller?.abort();
                return send(200, { job: account.job });
            }
            if (method === 'POST' && action === 'logout') {
                return await exclusive(account, async () => {
                    await account.browser.close();
                    accounts.delete(account.id);
                    if (!accounts.size && !opening) {
                        owner = null;
                        res.setHeader('Set-Cookie', cookie('') + '; Max-Age=0');
                    }
                    return send(200, { signedIn: connected() });
                });
            }
            if (account.browser.closed) return send(409, { error: '这个学习通窗口已关闭，请重新添加账号。' });
            if (method === 'POST' && action === 'show-browser') {
                if (account.busy) return send(409, { error: '正在读取该账号，请稍候。' });
                if (account.controller) await account.browser.show();
                else await exclusive(account, () => account.browser.show());
                return send(200, { shown: true });
            }
            if ((method === 'GET' || method === 'POST') && action === 'courses') {
                return await exclusive(account, async () => {
                    account.courses = [];
                    const data = await account.browser.listCourses();
                    account.courses = data.filter(course => [course.courseid, course.clazzid, course.personid].every(v => /^\d+$/.test(v)))
                        .map(course => ({
                            ...course, key: createHash('sha256').update([account.id, course.courseid, course.clazzid, course.personid].join('/')).digest('hex')
                        }));
                    return send(200, { courses: account.courses.map(({ key, name, link }) => ({ key, name: name.trim(), link })) });
                });
            }
            if (method === 'POST' && (action === 'rename' || action === 'job')) {
                const body = await readJson(req);
                if (!ownsPanel() || accounts.get(account.id) !== account || account.browser.closed || account.busy) {
                    return send(409, { error: '这个账号的连接状态已变化，请稍后再试。' });
                }
                if (action === 'rename') {
                    const label = typeof body?.label === 'string' ? body.label.trim() : '';
                    if (!label || label.length > 24) return send(400, { error: '请输入 1 至 24 个字符的备注。' });
                    account.label = label;
                    return send(200, { label });
                }
                if (account.controller) return send(409, { error: '这个账号已有任务在运行。' });
                const course = account.courses.find(item => item.key === body?.key);
                if (!course) return send(400, { error: '请先读取并选择这个账号的课程。' });
                const controller = new AbortController();
                account.controller = controller;
                const { signal } = controller;
                const job = account.job = {
                    state: 'running', key: course.key, course: course.name.trim(), courseUrl: course.link,
                    submitQuiz: body.submitQuiz === true, chapter: '', chapters: 0, scanned: 0,
                    found: 0, confirmed: 0, unconfirmed: 0
                };
                void (async () => {
                    try {
                        await account.browser.runCourse(course, {
                            signal, fillQuiz: body.fillQuiz === true, submitQuiz: job.submitQuiz
                        }, job);
                        job.state = signal.aborted ? 'stopped' : 'finished';
                    } catch (error) {
                        job.state = signal.aborted ? 'stopped' : 'failed';
                        if (!signal.aborted) job.error = error instanceof Error ? error.message : '任务中断。';
                    } finally {
                        account.controller = null;
                    }
                })();
                return send(202, { job });
            }
            return send(404, { error: '页面不存在。' });
        } catch (error) {
            if (!res.headersSent) send(error instanceof RequestError ? error.status : 502,
                { error: error instanceof Error ? error.message : '请求失败，请检查网络。' });
        }
    });
    server.once('close', () => {
        closing = true;
        for (const account of accounts.values()) {
            account.controller?.abort();
            void account.browser.close();
        }
    });
    return server;
}

function openPanel(port) {
    const link = 'http://' + host + ':' + port + '/';
    console.log('AutoStudy: ' + link);
    if (process.argv.includes('--open') && process.platform === 'win32') {
        execFile('powershell.exe', ['-NoProfile', '-NonInteractive', '-Command', "Start-Process '" + link + "'"],
            { windowsHide: true }, error => { if (error) console.log('请在浏览器中打开 ' + link); });
    }
}

async function start() {
    // Reuse a running multi-account panel. An older version may still have an active player.
    for (const port of ports) {
        try {
            const response = await fetch('http://' + host + ':' + port + '/health',
                { signal: AbortSignal.timeout(1000), redirect: 'error' });
            const data = await response.json();
            if (data.app === appId && data.multiAccount) return openPanel(port);
        } catch {}
    }
    const server = createApp();
    function listen(index) {
        const port = ports[index];
        const onError = error => {
            server.removeListener('listening', started);
            if (error.code === 'EADDRINUSE' && index + 1 < ports.length) return listen(index + 1);
            console.error('Cannot start AutoStudy on port ' + port + ' (' + error.code + ')');
            process.exitCode = 1;
        };
        function started() {
            server.removeListener('error', onError);
            console.log('Keep this window open. Press Ctrl+C to exit.');
            openPanel(server.address().port);
        }
        server.once('error', onError);
        server.once('listening', started);
        server.listen(port, host);
    }
    listen(0);
}

if (require.main === module) void start();

module.exports = { createApp };

const path = require('node:path');
const { spawn } = require('node:child_process');
const { createInterface } = require('node:readline');

const root = path.resolve(__dirname, '../../../..');
const python = path.join(root, '.venv', 'Scripts', 'python.exe');
const jobFields = ['phase', 'chapter', 'chapterUrl', 'chapters', 'scanned', 'found',
    'confirmed', 'unconfirmed', 'position', 'duration'];

module.exports = function openBrowserSession() {
    const child = spawn(python, ['-u', '-m', 'AutoStudy.browser_player'], {
        cwd: root, windowsHide: true, stdio: ['pipe', 'pipe', 'ignore']
    });
    const lines = createInterface({ input: child.stdout });
    let closed = false;
    let pending = null;
    let nextId = 0;
    let closeTimer;
    let exitMessage = '学习通窗口已关闭，请重新连接。';
    const exited = new Promise(resolve => {
        child.once('close', () => {
            closed = true;
            clearTimeout(closeTimer);
            lines.close();
            pending?.reject(new Error(exitMessage));
            pending = null;
            resolve();
        });
    });

    child.stdin.on('error', () => {});
    child.once('error', () => {
        exitMessage = '无法启动学习通浏览器，请检查本机的 Python 和 Chromium。';
    });
    lines.on('line', line => {
        if (!pending) return;
        let event;
        try { event = JSON.parse(line); } catch { return; }
        if (event.type === 'status' && pending.job) {
            for (const key of jobFields) {
                if (Object.hasOwn(event, key)) pending.job[key] = event[key];
            }
        } else if (event.type === 'response' && event.id === pending.id) {
            const request = pending;
            pending = null;
            if (event.error) request.reject(new Error(event.error));
            else request.resolve(event.result);
        }
    });

    function request(action, spec, job) {
        if (closed) return Promise.reject(new Error(exitMessage));
        if (pending) return Promise.reject(new Error('学习通正在处理上一项操作，请稍候。'));
        return new Promise((resolve, reject) => {
            const id = ++nextId;
            pending = { id, resolve, reject, job };
            child.stdin.write(JSON.stringify({ id, action, spec }) + '\n', error => {
                if (error && pending?.id === id) {
                    pending = null;
                    reject(new Error(exitMessage));
                }
            });
        });
    }

    function close() {
        if (!closed) {
            closed = true;
            child.stdin.end();
            closeTimer = setTimeout(() => child.kill(), 8000);
            closeTimer.unref();
        }
        return exited;
    }

    return {
        get closed() { return closed; },
        show: async () => {
            if (!pending?.job) return request('open');
            // The player handles focus on its own thread at the next playback check.
            child.stdin.write('{"action":"focus"}\n');
        },
        listCourses: () => request('courses'),
        close,
        async runCourse(course, { signal, fillQuiz, submitQuiz }, job) {
            signal.throwIfAborted();
            let stopTimer;
            const stop = () => {
                child.stdin.write('{"action":"stop"}\n');
                stopTimer = setTimeout(close, 8000);
                stopTimer.unref();
            };
            signal.addEventListener('abort', stop, { once: true });
            try {
                await request('run', { course, fillQuiz, submitQuiz }, job);
            } finally {
                clearTimeout(stopTimer);
                signal.removeEventListener('abort', stop);
            }
        }
    };
};

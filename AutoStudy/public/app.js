const select = selector => document.querySelector(selector);
const cards = new Map();
const add = select('#sign-in');
const runAll = select('#run-all');
let opening = false;
let online = false;
let revision = 0;
let pollTimer;

function message(el, text = '', error = false) {
    el.textContent = text;
    el.classList.toggle('error', error);
    el.hidden = !text;
}

async function api(path, body) {
    let response;
    try {
        response = await fetch('/api/accounts' + path, body === undefined ? undefined : {
            method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body)
        });
    } catch {
        throw new Error('本地服务连接失败，请检查启动窗口是否还在运行。');
    }
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || '请求失败，请稍后再试。');
    return data;
}

function summary() {
    const all = [...cards.values()];
    const connected = all.filter(card => card.account.connected).length;
    const running = all.filter(card => card.running).length;
    select('#summary').textContent = all.length
        ? '已连接 ' + connected + ' 个账号　·　' + running + ' 个任务进行中'
        : '在同一页管理多个账号，分别选课、播放和查看进度。';
    select('#empty').hidden = all.length > 0;
    runAll.hidden = all.length < 2;
    const ready = all.filter(card => card.queued);
    runAll.disabled = !ready.length || !online;
    runAll.textContent = ready.length ? '开始已选课程（' + ready.length + '）' : '开始已选课程';
    add.disabled = opening || !online;
    add.querySelector('span').textContent = opening ? '正在打开窗口…' : '添加账号';
}

function clock(seconds) {
    const value = Math.max(0, Math.floor(seconds || 0));
    return Math.floor(value / 60) + ':' + String(value % 60).padStart(2, '0');
}

class AccountCard {
    constructor(account) {
        this.root = select('#account-template').content.firstElementChild.cloneNode(true);
        this.field = name => this.root.querySelector(name);
        this.courses = this.field('select');
        this.quiz = this.field('.quiz input');
        this.notice = this.field('.notice');
        this.rename = this.field('.rename');
        this.label = this.field('.rename input');
        this.busy = false;
        this.catalog = '';
        this.jobKey = '';
        this.field('.refresh').onclick = () => this.perform('courses');
        this.field('.show').onclick = () => this.perform('show-browser');
        this.field('.logout').onclick = () => this.perform('logout');
        this.field('.stop').onclick = () => this.perform('stop');
        this.field('.run').onclick = () => this.start();
        this.courses.onchange = () => {
            this.selected = Boolean(this.courses.value);
            this.render();
            summary();
        };
        this.field('.edit').onclick = () => {
            this.label.value = this.account.label;
            this.editing(true);
            this.label.select();
        };
        this.field('.cancel').onclick = () => this.editing(false);
        this.label.onkeydown = event => { if (event.key === 'Escape') this.editing(false); };
        this.rename.onsubmit = event => {
            event.preventDefault();
            this.perform('rename', { label: this.label.value.trim() });
        };
        this.update(account);
        select('#accounts').append(this.root);
    }

    editing(enabled) {
        this.rename.hidden = !enabled;
        this.field('.title-row').hidden = enabled;
    }

    get running() { return this.account.job?.state === 'running'; }

    get canStart() {
        return this.account.connected && !this.busy && !this.account.busy && !this.running && Boolean(this.courses.value);
    }

    get queued() { return this.canStart && this.selected; }

    update(account) {
        this.account = account;
        const catalog = JSON.stringify(account.courses);
        if (catalog !== this.catalog) {
            const previous = this.courses.value;
            this.catalog = catalog;
            this.courses.replaceChildren(new Option(account.courses.length ? '请选择课程' : '登录后请读取课程', ''));
            for (const course of account.courses) this.courses.add(new Option(course.name || '未命名课程', course.key));
            if (account.courses.some(course => course.key === previous)) this.courses.value = previous;
        }
        const job = account.job;
        if (job && (this.jobKey !== job.key || this.running)) {
            this.selected = false;
            this.jobKey = job.key;
            this.courses.value = job.key;
            this.quiz.checked = job.submitQuiz;
        }
        this.render();
    }

    render() {
        const { job, connected, label, courses } = this.account;
        const locked = this.busy || this.account.busy;
        const blocked = locked || !connected || this.running;
        const state = this.field('.state');
        this.root.setAttribute('aria-label', label);
        this.field('.name').textContent = label;
        const status = !connected ? 'closed' : job?.state || (courses.length ? 'ready' : 'new');
        state.textContent = {
            new: '等待读取', ready: '可播放', running: '进行中', stopped: '已停止',
            failed: '已中断', finished: '播放结束', closed: '窗口已关闭'
        }[status];
        state.className = 'state ' + status;
        this.field('.run').hidden = this.running || !connected;
        this.field('.run').disabled = !this.canStart;
        this.field('.stop').hidden = !this.running || !connected;
        this.field('.stop').disabled = locked;
        this.field('.refresh').disabled = blocked;
        this.field('.refresh span').textContent = this.busy === 'courses' ? '读取中…' : '读取课程';
        this.courses.disabled = blocked || !courses.length;
        this.quiz.disabled = blocked;
        this.field('.logout').disabled = locked || this.running;
        this.field('.logout').textContent = connected ? '断开连接' : '移除账号';
        this.field('.show').disabled = locked || !connected;
        this.field('.edit').disabled = locked || !connected;
        this.field('.job').hidden = !job;
        if (job) {
            this.field('.chapter').textContent = [job.course, job.chapter].filter(Boolean).join(' · ');
            this.field('.counter').textContent = '章节 ' + job.scanned + ' / ' + job.chapters;
            const progress = this.field('progress');
            progress.max = job.chapters || 1;
            progress.value = job.scanned;
            this.field('.stats').textContent = '发现视频 ' + job.found + '　已确认 ' + job.confirmed + '　未确认 ' + job.unconfirmed;
            this.field('.phase').textContent = this.running
                ? [job.phase, job.duration > 0 && clock(job.position) + ' / ' + clock(job.duration)].filter(Boolean).join(' · ')
                : '';
            message(this.field('.job-error'), job.error, true);
        }
        if (!connected) message(this.notice, '窗口已关闭。可移除此卡片，再点「添加账号」重新登录。');
    }

    start() {
        if (this.canStart) return this.perform('job', { key: this.courses.value, submitQuiz: this.quiz.checked });
    }

    async perform(action, body = {}) {
        if (this.busy) return;
        this.busy = action;
        revision++;
        schedule(1400);
        this.render();
        summary();
        message(this.notice);
        try {
            const data = await api('/' + this.account.id + '/' + action, body);
            if (action === 'logout') {
                this.root.remove();
                cards.delete(this.account.id);
            } else if (action === 'courses') {
                this.update({ ...this.account, courses: data.courses });
                if (!data.courses.length) message(this.notice, '暂未读到课程，请在对应的学习通窗口核对登录状态。');
            } else if (action === 'rename') {
                this.account.label = data.label;
                this.editing(false);
            } else if (action === 'job' || action === 'stop') {
                this.selected = false;
                this.update({ ...this.account, job: data.job });
            }
        } catch (error) {
            message(this.notice, error.message, true);
        } finally {
            revision++;
            this.busy = false;
            this.render();
            summary();
            schedule(120);
        }
    }
}

function schedule(delay) {
    clearTimeout(pollTimer);
    pollTimer = setTimeout(sync, delay);
}

async function sync() {
    const ticket = ++revision;
    try {
        const { accounts } = await api('');
        if (ticket !== revision) return;
        if (!online) message(select('#message'));
        online = true;
        select('#connection').classList.remove('offline');
        select('#connection').textContent = '本机运行';
        for (const account of accounts) {
            const card = cards.get(account.id);
            if (!card) cards.set(account.id, new AccountCard(account));
            else if (!card.busy) card.update(account);
        }
        for (const [id, card] of cards) {
            if (!card.busy && !accounts.some(item => item.id === id)) {
                card.root.remove();
                cards.delete(id);
            }
        }
        summary();
    } catch (error) {
        if (ticket !== revision) return;
        online = false;
        select('#connection').textContent = '正在重连';
        select('#connection').classList.add('offline');
        message(select('#message'), error.message, true);
        summary();
    } finally {
        if (ticket === revision) schedule(online && cards.size ? 1400 : 3500);
    }
}

add.onclick = async () => {
    if (opening) return;
    opening = true;
    revision++;
    schedule(1400);
    summary();
    message(select('#message'));
    try {
        const { account } = await api('', {});
        let card = cards.get(account.id);
        if (!card) {
            card = new AccountCard(account);
            cards.set(account.id, card);
        }
        message(card.notice, '请在新窗口登录这个账号，然后点击「读取课程」。');
        card.root.scrollIntoView({ block: 'nearest' });
    } catch (error) {
        message(select('#message'), error.message, true);
    } finally {
        opening = false;
        revision++;
        summary();
        schedule(150);
    }
};

runAll.onclick = () => {
    for (const card of cards.values()) if (card.queued) void card.start();
};
void sync();

// Transport for the original AutoStudy course and video modules.
function chaoxingUrl(raw, base) {
    const url = new URL(raw, base);
    if (!['http:', 'https:'].includes(url.protocol) || url.username || url.password ||
        url.port || !/^(?:[a-z0-9-]+\.)+chaoxing\.com$/i.test(url.hostname)) {
        throw new Error('学习通返回了不支持的地址，操作已停止。');
    }
    url.protocol = 'https:';
    return url;
}

async function request(raw, method = 'get', data = {}, options = {}) {
    const url = chaoxingUrl(raw);
    const headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/136.0.0.0 Safari/537.36',
        'Accept-Language': 'zh-CN',
        ...options.headers
    };
    if (options.cookie) {
        headers.Cookie = Object.entries(options.cookie).map(([key, value]) => key + '=' + value).join('; ');
    }
    const params = new URLSearchParams();
    for (const [key, value] of Object.entries(data)) {
        if (value !== undefined && value !== null) params.set(key, value);
    }
    let body;
    if (method === 'post') {
        headers['X-Requested-With'] = 'XMLHttpRequest';
        body = params;
    } else {
        for (const [key, value] of params) url.searchParams.set(key, value);
    }
    const timeout = AbortSignal.timeout(20000);
    const signal = options.signal ? AbortSignal.any([timeout, options.signal]) : timeout;
    let response, value;
    try {
        response = await fetch(url, { method: method.toUpperCase(), headers, body, signal, redirect: 'manual' });
        value = await response.text();
    } catch (error) {
        if (options.signal?.aborted) throw options.signal.reason;
        throw new Error('连接学习通失败或超时。请检查网络后再试。');
    }
    const redirect = response.status >= 300 && response.status < 400;
    const location = redirect ? response.headers.get('location') : null;
    if (!response.ok && !(options.allowRedirect && redirect)) {
        const status = '（HTTP ' + response.status + '）';
        if (response.status === 401 || (redirect && /(?:^|\/)login(?:[/?#]|$)/i.test(location ?? ''))) {
            throw new Error('学习通登录会话已失效' + status + '。请退出 AutoStudy 后重新登录。');
        }
        if (response.status === 429) {
            throw new Error('学习通限制了请求频率' + status + '。请稍后再试。');
        }
        if (response.status === 403) {
            throw new Error('学习通拒绝了 AutoStudy 的请求' + status + '。可以在官网继续观看。');
        }
        if (redirect) {
            throw new Error('学习通将请求跳转到其他页面' + status + '。请在官网打开同一节视频，查看是否要求验证。');
        }
        throw new Error('学习通接口返回错误' + status + '。');
    }
    try { value = JSON.parse(value); } catch {}
    return {
        data: value,
        cookie: response.headers.getSetCookie(),
        location
    };
}

module.exports = request;
module.exports.chaoxingUrl = chaoxingUrl;
module.exports.pageLink = (href, base) => {
    if (typeof href !== 'string' || !href.trim() || /^[#?]/.test(href.trim())) return null;
    try {
        return chaoxingUrl(href, base);
    } catch {
        return null;
    }
};

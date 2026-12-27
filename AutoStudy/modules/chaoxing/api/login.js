const { createCipheriv } = require('node:crypto');
const request = require('../chaoxingRequest');
const { chaoxingUrl } = request;

// Matches the HTTPS login form served by passport2.chaoxing.com.
function encrypt(value) {
    const key = Buffer.from('u2oh6Vu^HWe4_AES');
    const cipher = createCipheriv('aes-128-cbc', key, key);
    return Buffer.concat([cipher.update(value, 'utf8'), cipher.final()]).toString('base64');
}

function addCookies(jar, cookies) {
    for (const cookie of cookies) {
        const match = /^([\w.-]+)=([^;\r\n]*)/.exec(cookie);
        if (!match) continue;
        if (match[2]) jar[match[1]] = match[2];
        else delete jar[match[1]];
    }
}

module.exports = async function login(uname, password) {
    const origin = 'https://passport2.chaoxing.com';
    const landing = 'https://i.chaoxing.com';
    const auth = await request(origin + '/fanyalogin', 'post', {
        fid: '-1',
        uname: encrypt(uname),
        password: encrypt(password),
        refer: encodeURIComponent(landing),
        t: 'true',
        forbidotherlogin: '0',
        validate: '',
        doubleFactorLogin: '0',
        independentId: '0',
        independentNameId: '0'
    }, { headers: { Origin: origin, Referer: origin + '/login' } });
    if (auth.data?.containTwoFactorLogin || auth.data?.weakpwd) {
        throw new Error('账号需要额外验证或修改密码，请先到学习通官网处理。');
    }
    if (auth.data?.status !== true) {
        const message = typeof auth.data?.msg2 === 'string' ? auth.data.msg2.slice(0, 140) : '';
        throw new Error(message || '学习通未能登录。请在官网核对账号或查看是否需要验证。');
    }
    const cookie = Object.create(null);
    addCookies(cookie, auth.cookie);
    let next = chaoxingUrl(typeof auth.data.url === 'string' && auth.data.url
        ? decodeURIComponent(auth.data.url) : landing, origin);
    for (let i = 0; i < 5 && next; i++) {
        if (/\/(?:login|login2|v11\/updateweakpwd)(?:\/|$)/i.test(next.pathname)) {
            throw new Error('学习通要求额外验证，请先在官网登录。');
        }
        const response = await request(next, 'get', {}, { cookie, allowRedirect: true });
        addCookies(cookie, response.cookie);
        next = response.location ? chaoxingUrl(response.location, next) : null;
    }
    if (next || !(cookie.UID || cookie._uid)) {
        throw new Error('学习通没有建立可用会话，请在官网检查登录状态。');
    }
    return cookie;
};

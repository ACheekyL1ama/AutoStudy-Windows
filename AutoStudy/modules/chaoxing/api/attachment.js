const request = require('../chaoxingRequest');

const host = 'https://mooc1.chaoxing.com';

const cheerio = require('cheerio');

async function attachment(params = {}, options = {}) {

    /*
      courseId: 219802873
      clazzid: 54961318
      chapterId: 470144782
      cpi: 170786324
      verificationcode:
      mooc2: 1
    */

    var { courseId, clazzid, chapterId, personid } = params;
    var result = await request('http://mooc1.chaoxing.com/mycourse/studentstudyAjax', 'post', {
        courseId: courseId,
        clazzid: clazzid,
        chapterId: chapterId,
        cpi: personid || '',
        verificationcode: '',
        mooc2: 1
    }, options);

    var $ = cheerio.load(result.data);

    var $tabBtns = $('#prev_tab .prev_ul > li'),
        iframeSrc = $('#iframe').prop('src');

    // 并发请求获取iframe资源
    if (!iframeSrc) {
        throw new Error('无法识别章节页面；可能需要验证，或学习通页面已更新。');
    }
    const cardUrls = Array.from({ length: $tabBtns.length || 1 }, (_, index) => {
        const url = request.chaoxingUrl(iframeSrc, host);
        if ($tabBtns.length) url.searchParams.set('num', index);
        return url;
    });

    return Promise.all(cardUrls.map(url => request(url, 'get', {}, options))).then(documents => {
        var resources = [],
            mArgRule = /mArg\s*=\s*{(.+)}/;
        documents.forEach(function (doc, index) {
            if (typeof doc.data !== 'string') return;
            var mArg = doc.data.match(mArgRule);
            if (mArg) {
                const resource = JSON.parse(mArg[0].replace(/mArg\s*=\s*/, ''));
                resources.push({ ...resource, cardUrl: cardUrls[index] });
            }
        });
        return {
            attachments: resources
        };
    });
}

module.exports = attachment;

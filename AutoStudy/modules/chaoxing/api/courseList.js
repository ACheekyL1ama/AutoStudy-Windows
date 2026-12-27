const request = require('../chaoxingRequest');

// 和jQuery一样的选择器
const cheerio = require('cheerio');
const chapterListUrl = 'https://mooc1.chaoxing.com/mycourse/studentstudycourselist';

module.exports = async function (params, options) {
    var { courseId, clazzid, personid } = params;

    var result = await request(chapterListUrl, 'get', {
        courseId: courseId,
        chapterId: '',
        clazzid: clazzid,
        mooc2: 1,
        cpi: personid || ''
    }, options);

    var $ = cheerio.load(result['data']);

    var course_data = [];

    $('[onclick^=getTeacherAjax]').each((index, element) => {

        const row = $(element);
        const args = row.attr('onclick').match(/\((.+)\)/)?.[1].replace(/'/g, '').split(',');
        if (!args) return;
        const chapterLink = request.pageLink(row.attr('href'), chapterListUrl);
        const chapterId = args[2]?.trim();
        const directLink = chapterId && chapterLink?.searchParams.get('chapterId') === chapterId
            ? chapterLink.href : null;
        var posCatalog_select = row.parents('.posCatalog_level').siblings('.posCatalog_select')

        course_data.push({
            section_name: row.attr('title') || row.text().trim(),
            data: args,
            link: directLink,
            chapter_name: posCatalog_select.find('span').attr('title'),
            id: posCatalog_select.attr('id'),
            isPass: row.siblings('.prevTips').hasClass('icon_Completed')
        });

    });

    return result['data'] = course_data, result;
}

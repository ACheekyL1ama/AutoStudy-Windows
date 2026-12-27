const request = require('../chaoxingRequest');

const cheerio = require('cheerio');
const courseListUrl = 'https://mooc1-1.chaoxing.com/visit/courselistdata';

module.exports = async function (params, options) {

    var { data } = await request(courseListUrl, 'get', {
        courseType: 1,
        courseFolderId: 0,
        baseEducation: 0,
        courseFolderSize: 0
    }, options);

    var $ = cheerio.load(data),
        lists = [];

    $('#courseList').children('li').each(function (index, el) {
        var $el = $(el);
        lists.push({
            name: $el.find('.course-name').text(),
            courseid: $el.attr('courseid'),
            personid: $el.attr('personid'),
            clazzid: $el.attr('clazzid'),
            link: request.pageLink($el.children('.course-cover').find('a').attr('href'), courseListUrl)?.href ?? null
        });
    });

    return {
        data: lists
    }
}

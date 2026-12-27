// Adapted from AutoStudy's automatic.js for one local session at a time.
const { setTimeout: delay } = require('node:timers/promises');
const getSubjects = require('./courseList');
const getAttachments = require('./attachment');
const saveStatus = require('./saveStatus');

module.exports = async function runCourse(course, options, job) {
    const courseInfo = { courseId: course.courseid, clazzid: course.clazzid, personid: course.personid };
    const { data } = await getSubjects(courseInfo, options);
    if (!data.length) throw new Error('未识别到章节。学习通的目录格式可能已经更新。');
    const subjects = data.filter(item => !item.isPass);
    job.chapters = subjects.length;
    for (const subject of subjects) {
        options.signal.throwIfAborted();
        const [courseId, clazzid, chapterId] = subject.data.map(value => value.trim());
        if (![courseId, clazzid, chapterId].every(value => /^\d+$/.test(value))) {
            throw new Error('无法识别章节编号。');
        }
        job.chapter = [subject.chapter_name, subject.section_name].filter(Boolean).join(' / ');
        job.chapterUrl = subject.link;
        const { attachments } = await getAttachments({ ...courseInfo, courseId, clazzid, chapterId }, options);
        for (const resource of attachments) {
            const defaults = resource?.defaults;
            for (const video of Array.isArray(resource?.attachments) ? resource.attachments : []) {
                const property = video.property || {};
                if (!/video|\.mp4/i.test([video.type, property.type].join(' '))) continue;
                if (video.isPassed === true || video.job === false) continue;
                options.signal.throwIfAborted();
                job.found++;
                const objectId = video.objectId || property.objectid;
                const jobId = property._jobid || video.jobid;
                if (!defaults?.reportUrl || !defaults.userid || !defaults.clazzId || !objectId || !jobId) {
                    job.unconfirmed++;
                    continue;
                }
                const result = await saveStatus({
                    clazzId: defaults.clazzId, userid: defaults.userid, reportUrl: defaults.reportUrl,
                    cardUrl: resource.cardUrl, objectId, otherInfo: video.otherInfo, jobid: jobId, rt: property.rt
                }, options).catch(error => {
                    job.unconfirmed++;
                    throw error;
                });
                if (result.data?.isPassed === true) job.confirmed++;
                else job.unconfirmed++;
                await delay(2000, undefined, { signal: options.signal });
            }
        }
        job.scanned++;
    }
};

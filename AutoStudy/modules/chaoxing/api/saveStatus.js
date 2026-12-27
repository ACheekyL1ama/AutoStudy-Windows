const request = require('../chaoxingRequest');

const { createHash } = require('node:crypto');
const md5 = value => createHash('md5').update(value).digest('hex');

module.exports = async (params, options) => {
    const playerUrl = request.chaoxingUrl('/ananas/modules/video/index.html', params.cardUrl);
    const videoOptions = { ...options, headers: { ...options.headers, Referer: playerUrl.href } };
    const { data: info } = await getAttachmentInfo(params, videoOptions, playerUrl).catch(error => {
        options.signal?.throwIfAborted();
        throw new Error('读取视频信息失败：' + error.message, { cause: error });
    });
    if (!info?.dtoken || !Number.isFinite(Number(info.duration)) || Number(info.duration) <= 0) {
        throw new Error('读取视频信息失败：学习通未返回有效的视频时长或任务凭据。');
    }

    params['dtoken'] = info['dtoken'];
    params['duration'] = info['duration'];

    const { data } = await saveStatus(params, videoOptions).catch(error => {
        options.signal?.throwIfAborted();
        throw new Error('上报视频进度失败：' + error.message, { cause: error });
    });
    if (typeof data?.isPassed !== 'boolean') {
        throw new Error('上报视频进度失败：学习通没有返回可确认的结果。请在官网检查该视频。');
    }
    if (!data.isPassed && (data.videoTimeLimit === true || data.hasJobLimit === true)) {
        throw new Error('学习通提示有观看时长或任务数量限制。请在官网查看并继续学习。');
    }
    return { data };
}

async function saveStatus(params, options) {

    var duration = params['duration'],
        playTime = duration * 1000,
        clazzId = params['clazzId'],
        clipTime = 0 + '_' + duration,
        objectId = params['objectId'],
        otherInfo = params['otherInfo'],
        jobid = params['jobid'],
        userid = params['userid'],
        enc = `[${clazzId}][${userid}][${jobid}][${objectId}][${playTime}][d_yHJ!$pdA~5][${duration * 1000}][${clipTime}]`;

    // '[clazzId][userid][jobid][objectId][已播放毫秒]["d_yHJ!$pdA~5"][duration * 1000][0_endTime]'
    // "[59093676][57949954][1582641044173926][211ceda28b40271afa2c8121f51d845f][9000][d_yHJ!$pdA~5][1476000][0_1476]"

    const reportUrl = request.chaoxingUrl(params.reportUrl, params.cardUrl);
    reportUrl.pathname = reportUrl.pathname.replace(/\/+$/, '') + '/' + encodeURIComponent(params.dtoken);
    return request(reportUrl, 'get', {
        clazzId: clazzId,
        playingTime: playTime / 1000,
        duration: duration,
        clipTime: clipTime,
        objectId: objectId,
        otherInfo: otherInfo,
        jobid: jobid,
        userid: userid,
        isdrag: '4',
        view: 'pc',
        enc: md5(enc),
        rt: params['rt'] || '0.9',
        dtype: 'Video',
        _t: Date.now()
    }, options);
}

//  获取附件信息
function getAttachmentInfo(params, options, playerUrl) {
    const url = new URL('/ananas/status/' + encodeURIComponent(params.objectId), playerUrl);
    return request(url, 'get', {
        k: options.cookie.fid || '',
        flag: 'normal',
        ro: 0,
        _dc: Date.now()
    }, options);
}

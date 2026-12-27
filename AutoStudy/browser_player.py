"""Drive the official player and report completion only when its task badge changes."""
import json
import math
import os
import queue
import re
import sys
import threading
import time
from pathlib import Path
from contextlib import contextmanager
from urllib.parse import urlencode, urljoin, urlsplit

from bs4 import BeautifulSoup
from playwright.sync_api import Error, sync_playwright

from AutoStudy.chapter_quiz import QuizError
from AutoStudy.video_quiz import handle_video_quiz

ROOT = Path(__file__).resolve().parent.parent
CATALOG = 'https://mooc1-1.chaoxing.com/visit/courselistdata'
HOME = 'https://i.chaoxing.com/'
CHAPTERS = "[onclick^='getTeacherAjax']:visible, .chapter_item:visible, .chapter-item:visible"
VERIFY = (
    'input[type=password]:visible, input[placeholder*=验证码]:visible, '
    '#captcha:visible, .captcha:visible, iframe[src*=captcha]:visible, iframe[src*="verify"]:visible'
)
BLOCKED = re.compile('拖动滑块|请完成验证|访问过于频繁|人机验证|请先登录|请完成安全验证')
PLAYBACK_PROMPT = re.compile('请完成答题|请先作答|请完成.*检测|请将.*窗口|切换.*窗口.*暂停|人脸识别')
SESSION_WARNING = re.compile(r'多终端登[录陆]|判定异常学习|检测到异常学习')
SESSION_MESSAGE = '学习通提示多终端登录或异常学习，任务已停止。请退出其他设备或浏览器的学习通，再重新连接。'
TASK_TABS = '#prev_tab li, #prev_tab a, [role=tab]'
TASK_NUMBER = r'(?:第[一二三四五六七八九十\d]+[章节单元]|(?:\d+[.．、-])*\d+[.．、]?)?\s*'
TASK_STATUS = r'\s*(?:[（(]\s*(?:\d+|未完成|已完成|待完成)\s*[）)]|未完成|已完成|待完成)?\s*'
CHAPTER_TEST = re.compile(r'^\s*' + TASK_NUMBER + r'(?:章节|章节内容|章末|本章(?:单元)?|单元)(?:测试|测验|自测|练习)题?' + TASK_STATUS + '$')
VIDEO_TAB = re.compile(r'^\s*' + TASK_NUMBER + r'视频(?:任务|学习|观看)?' + TASK_STATUS + '$')
DOC_PATH = re.compile(r'/ananas/modules/(?:pdf|ppt|doc|document|office|read)/|/(?:pdf|ppt)/index\.html', re.I)
DOC_NEXT = (
    '.mkeRbtn:visible, .nextBtn:visible, .turnpage_Btn .next:visible, #nextBtn:visible, '
    '[title*="下一页"]:visible, button:visible:has-text("下一页"), a:visible:has-text("下一页")'
)
NEXT_LOCKED = re.compile(
    r'当前章节还有任务未完成|请先完成(?:上一|前一|前置|当前|本)(?:节|章|任务)|'
    r'(?:上一|前一)(?:章节|节|章).{0,16}未完成|完成.{0,20}(?:才能|后才可).{0,12}(?:解锁|进入下一)|尚未解锁'
)


class PlaybackError(Exception):
    pass


class LearningDialogs:
    def __init__(self, context):
        self.context = context
        self.warning = False
        self.handler = None

    def receive(self, dialog):
        if SESSION_WARNING.search(dialog.message):
            self.warning = True
            dialog.dismiss()
        elif self.handler is not None:
            self.handler(dialog)
        else:
            dialog.dismiss()

    def check(self):
        if self.warning:
            raise PlaybackError(SESSION_MESSAGE)

    @contextmanager
    def listen(self):
        def listener(dialog):
            self.receive(dialog)

        self.context.on('dialog', listener)
        try:
            yield self
        finally:
            self.context.remove_listener('dialog', listener)

    @contextmanager
    def route(self, handler):
        old_handler = self.handler
        self.handler = handler
        try:
            yield
        finally:
            self.handler = old_handler


def official(url, base='https://i.chaoxing.com/'):
    if not url:
        return None
    address = urljoin(base, url)
    parsed = urlsplit(address)
    if parsed.scheme in ('https', 'http') and (parsed.hostname or '').endswith('.chaoxing.com'):
        if not parsed.username and not parsed.password and not parsed.port:
            return parsed._replace(scheme='https').geturl()
    return None


def frames(page):
    return [frame for frame in page.frames if official(frame.url)]


def safe_page_summary(context):
    return {'pages': [
        {'host': urlsplit(page.url).hostname, 'path': urlsplit(page.url).path,
         'frames': [
             {'path': urlsplit(frame.url).path, 'chapterRows': frame.locator(CHAPTERS).count(),
              'videos': frame.locator('video:visible').evaluate_all(
                  'nodes => nodes.map(v => ({time:v.currentTime, paused:v.paused, ended:v.ended, rate:v.playbackRate}))'),
              'notices': frame.locator('body').evaluate(r"""el => el.innerText.split('\n')
                   .map(s => s.trim()).filter(s => s.length < 130 &&
                   /播放|暂停|验证|网络|答题|检测|切换|断开|异常|提醒|继续观看|确定|允许/.test(s)).slice(0, 25)""")
                   if frame.locator('body').count() else []}
             for frame in frames(page)
         ],
         'firstRows': [{'title': item['title'], 'done': item['done'], 'locked': item['locked']}
                       for _, item in rows(page)[:5]]}
        for page in context.pages if not page.is_closed()
    ]}


def list_browser_courses(page, dialogs):
    dialogs.check()
    if (urlsplit(page.url).hostname or '').startswith('passport'):
        raise PlaybackError('请先在打开的学习通窗口完成登录，再点击读取课程。')
    query = urlencode({
        'courseType': 1, 'courseFolderId': 0, 'baseEducation': 0, 'courseFolderSize': 0
    })
    page.goto(CATALOG + '?' + query, wait_until='domcontentloaded', timeout=25000)
    dialogs.check()
    if blocked(page):
        raise PlaybackError('请在同一个学习通窗口完成登录或验证，再点击读取课程。')
    catalog = BeautifulSoup(page.content(), 'html.parser').select_one('#courseList')
    if catalog is None:
        raise PlaybackError('这个学习通页面没有返回课程目录，请确认登录状态后重试。')
    courses = []
    for item in catalog.find_all('li', recursive=False):
        title = item.select_one('.course-name')
        anchor = item.select_one('.course-cover a[href]')
        if title:
            courses.append({
                'name': title.get_text(strip=True),
                'courseid': item.get('courseid'),
                'clazzid': item.get('clazzid'),
                'personid': item.get('personid'),
                'link': official(anchor.get('href'), CATALOG) if anchor else None,
            })
    return courses


def resolve_course(page, course, dialogs):
    link = official(course.get('link'))
    if link:
        return link
    matched = [item['link'] for item in list_browser_courses(page, dialogs)
               if item['link'] and item['name'] == course['name'].strip()]
    if len(set(matched)) != 1:
        raise PlaybackError('未能唯一找到所选课程。请确认学习通已登录且课程列表里有这门课。')
    return matched[0]


def pause(page):
    for frame in frames(page):
        try:
            frame.locator('video').evaluate_all('videos => videos.forEach(video => video.pause())')
        except Error:
            pass


def blocked(page):
    if not official(page.url):
        raise PlaybackError('浏览器离开了学习通，任务已暂停。')
    if (urlsplit(page.url).hostname or '').startswith('passport'):
        return True
    for frame in frames(page):
        try:
            if frame.get_by_text(SESSION_WARNING).filter(visible=True).count():
                raise PlaybackError(SESSION_MESSAGE)
            if frame.locator(VERIFY).count() or frame.get_by_text(BLOCKED).first.is_visible():
                return True
        except Error:
            pass
    return False


def rows(page):
    found = []
    seen = set()
    for frame in frames(page):
        group = frame.locator(CHAPTERS)
        for index, data in enumerate(group.evaluate_all(r"""nodes => nodes.map(node => {
            const titleNode = node.querySelector('.chapter_name,.chapter-title,.posCatalog_name');
            const title = node.getAttribute('title') || titleNode?.textContent || node.innerText;
            const anchor = node.querySelector('a[href]');
            const href = anchor?.getAttribute('href') || node.getAttribute('href');
            const key = node.getAttribute('onclick') || href || node.id || title;
            const evidence = (node.innerText || '') + ' ' + [...node.querySelectorAll('[title]')].map(x => x.title).join(' ');
            const completed = node.matches('[onclick^="getTeacherAjax"]') && node.parentElement?.querySelector(':scope > .prevTips.icon_Completed') ||
                node.querySelector('.icon_Completed') ||
                !/未完成|待完成/.test(evidence) && /任务点全部完成|(^|\s)已完成(\s|$)/.test(evidence);
            const directory = node.querySelector('.chapter_Thats_bnt,.chapter_item,.chapter-item,[onclick^="getTeacherAjax"]');
            return { title: (title || '').trim().replace(/\s+/g, ' '), key, href, done: !!completed,
                directory: !!directory, anchor: !!anchor, titleNode: !!titleNode,
                locked: node.getAttribute('aria-disabled') === 'true' || anchor?.getAttribute('aria-disabled') === 'true' ||
                    /暂未开放|未开放|不可访问|已关闭|无访问权限/.test(node.innerText) };
        })""")):
            if data['key'] and data['title'] and not data['directory'] and data['key'] not in seen:
                row = group.nth(index)
                if data['anchor'] and row.locator('a[href]:visible').count():
                    row = row.locator('a[href]:visible').first
                elif data['titleNode'] and row.locator('.chapter_name:visible,.chapter-title:visible,.posCatalog_name:visible').count():
                    row = row.locator('.chapter_name:visible,.chapter-title:visible,.posCatalog_name:visible').first
                found.append((row, data))
                seen.add(data['key'])
    return found


def visible_button(page, names, selector='a,button,[role=button],[role=tab]'):
    for frame in frames(page):
        locator = frame.locator(selector).filter(has_text=names)
        for index in range(min(locator.count(), 25)):
            button = locator.nth(index)
            if button.is_visible():
                return button
    return None


def chapter_test_page(page):
    labels = []
    for frame in frames(page):
        tabs = frame.locator('#prev_tab li:visible, [role=tab]:visible')
        labels.extend(label.strip() for label in tabs.all_inner_texts() if label.strip())
        if re.search(r'/work/(?:doHomeWorkNew|preview)(?:/|$)', urlsplit(frame.url).path, re.I):
            if not frame.parent_frame or frame.frame_element().is_visible():
                return True
    return bool(labels) and all(CHAPTER_TEST.fullmatch(label) for label in labels)


def matching_row(page, chapter):
    available = rows(page)
    exact = next((entry for entry in available if entry[1]['key'] == chapter['key']), None)
    if exact:
        return exact
    titled = [entry for entry in available if entry[1]['title'] == chapter['title']]
    return titled[0] if len(titled) == 1 else None


def video_on_page(page):
    for frame in frames(page):
        for index in range(frame.locator('video:visible').count()):
            video = frame.locator('video:visible').nth(index)
            try:
                if video.evaluate('v => v.getBoundingClientRect().width >= 120 && v.getBoundingClientRect().height >= 65'):
                    if not task_finished(frame):
                        return frame, video
            except Error:
                continue
    return None


def doc_frames_on_page(page):
    found = []
    for frame in frames(page):
        try:
            if frame.is_detached() or task_finished(frame):
                continue
            if frame.parent_frame and not frame.frame_element().is_visible():
                continue
            path = urlsplit(frame.url).path
            if DOC_PATH.search(path) or frame.locator('#panView:visible, .mkeRbtn:visible, .imglook:visible').count():
                found.append(frame)
        except Error:
            continue
    return found


def scroll_frame_step(target):
    moved = False
    try:
        moved = bool(target.evaluate(r"""() => {
            let changed = false;
            const seen = new Set();
            const nodes = [
                document.scrollingElement,
                document.documentElement,
                document.body,
                ...document.querySelectorAll('#img, .imglook, .fileBox, .pdfViewer, #viewerContainer, #panView, [style*="overflow"]')
            ];
            for (const el of nodes) {
                if (!el || seen.has(el)) continue;
                seen.add(el);
                const maxTop = el.scrollHeight - el.clientHeight;
                if (maxTop <= 4 || el.scrollTop >= maxTop - 2) continue;
                const before = el.scrollTop;
                const step = Math.max(400, Math.floor((el.clientHeight || 600) * 0.85));
                el.scrollTop = Math.min(maxTop, before + step);
                el.dispatchEvent(new Event('scroll', { bubbles: true }));
                if (el.scrollTop > before + 1) changed = true;
            }
            const winMax = Math.max(document.documentElement?.scrollHeight || 0, document.body?.scrollHeight || 0) - window.innerHeight;
            if (winMax > 4 && window.scrollY < winMax - 2) {
                const beforeY = window.scrollY;
                window.scrollBy(0, Math.max(400, Math.floor((window.innerHeight || 600) * 0.85)));
                window.dispatchEvent(new Event('scroll'));
                if (window.scrollY > beforeY + 1) changed = true;
            }
            return changed;
        }"""))
    except Error:
        pass
    for child in list(target.child_frames):
        if not child.is_detached():
            moved = scroll_frame_step(child) or moved
    return moved


def click_doc_next(target):
    targets = [target] + [child for child in target.child_frames if not child.is_detached()]
    for frame in targets:
        try:
            buttons = frame.locator(DOC_NEXT)
            for index in range(min(buttons.count(), 5)):
                button = buttons.nth(index)
                disabled = button.evaluate(r"""el => !!(
                    el.disabled ||
                    el.getAttribute('aria-disabled') === 'true' ||
                    /\bdisabled\b|disable/i.test(el.className || '')
                )""")
                if not disabled:
                    button.click(timeout=2000)
                    return True
        except Error:
            continue
    return False


def complete_documents(page, data, active, report, stats):
    docs = doc_frames_on_page(page)
    if not docs:
        return False
    handled = False
    for frame in docs:
        active()
        try:
            if frame.is_detached() or task_finished(frame):
                continue
            if frame.parent_frame:
                frame.frame_element().scroll_into_view_if_needed(timeout=3000)
        except Error:
            continue
        handled = True
        report('正在自动翻页/浏览 PPT 或文档任务', position=0, duration=0)
        deadline = time.monotonic() + 90
        stalled = 0
        confirmed = False
        while time.monotonic() < deadline:
            active()
            try:
                if frame.is_detached() or task_finished(frame):
                    confirmed = True
                    break
            except Error:
                break
            match = matching_row(page, data)
            if match and match[1]['done']:
                confirmed = True
                break
            moved = click_doc_next(frame)
            moved = scroll_frame_step(frame) or moved
            if moved:
                stalled = 0
                page.wait_for_timeout(550)
            else:
                stalled += 1
                page.wait_for_timeout(600)
                if stalled >= 8:
                    break
        if confirmed:
            stats['confirmed'] += 1
            report('学习通已确认 PPT/文档任务完成')
    return handled


def task_finished(frame):
    while frame.parent_frame:
        element = frame.frame_element()
        if element.evaluate("""el => {
            const job = el.closest('.ans-job');
            return !!(job && (job.classList.contains('ans-job-finished') ||
                job.querySelector('.ans-job-icon[aria-label*="已完成"]'))) ||
                !!el.closest('.ans-job-finished');
        }"""):
            return True
        frame = frame.parent_frame
    return False


def run(context, spec, emit, stopped=lambda: False, dialogs=None):
    if dialogs is None:
        with LearningDialogs(context).listen() as observer:
            return run(context, spec, emit, stopped, observer)
    dialogs.check()
    course = spec['course']
    page = context.pages[-1] if context.pages else context.new_page()
    link = resolve_course(page, course, dialogs)
    page.goto(link, wait_until='domcontentloaded', timeout=25000)
    page.bring_to_front()
    stats = {'chapters': 0, 'scanned': 0, 'found': 0, 'confirmed': 0, 'unconfirmed': 0}
    submit_tests = spec.get('submitQuiz') is True
    fill_tests = submit_tests or spec.get('fillQuiz') is True

    def report(message, **extra):
        emit({'type': 'status', 'phase': message, **stats, **extra})

    def active():
        dialogs.check()
        if stopped():
            raise PlaybackError('已停止。')
        if page.is_closed():
            raise PlaybackError('学习通播放窗口已关闭。')
        if blocked(page):
            pause(page)
            report('等待你在学习通窗口完成登录或验证')
            deadline = time.monotonic() + 300
            while blocked(page):
                if stopped() or page.is_closed() or time.monotonic() >= deadline:
                    raise PlaybackError('等待验证已结束，请完成验证后再试。')
                page.wait_for_timeout(1000)
            report('验证结束，正在检查播放器')

    def directory():
        nonlocal page
        for attempt in range(3):
            for _ in range(15):
                active()
                result = rows(page)
                if result:
                    return result
                page.wait_for_timeout(400)
            button = visible_button(page, re.compile(r'^\s*(章节|去学习|开始学习|继续学习)\s*$'))
            if button is None:
                break
            old_pages = set(context.pages)
            button.click(timeout=5000)
            page.wait_for_timeout(1000)
            opened = [item for item in context.pages if item not in old_pages and not item.is_closed()]
            if opened:
                page = opened[-1]
                page.wait_for_load_state('domcontentloaded', timeout=15000)
        raise PlaybackError('未识别到官网章节目录。请核对课程链接和登录状态。')

    def fill_chapter_test(data):
        nonlocal page
        from AutoStudy.chapter_quiz import (
            QuizAttempt, QuizReload, QuizResultTimeout, fill_quiz, questions, quiz_frame, quiz_submitted,
            submit_quiz, timed, visible_question_count,
        )

        pause(page)
        report('正在读取章节测验。如果显示开始答题，请在学习通打开题目。', position=0, duration=0)
        attempt = QuizAttempt(page.url)
        success = '学习通已确认测验完成，正在查找下一节'

        def current_frame():
            return quiz_frame(frames(page), attempt)

        def completed():
            if not attempt.result_page(page):
                return False
            current = matching_row(page, data)
            if current and current[1]['done']:
                return True
            frame = quiz_frame(frames(page), attempt, result=bool(attempt.work_url))
            return bool(frame and (task_finished(frame) or quiz_submitted(frame)))

        def check_chapter():
            active()
            if not attempt.same_page(page):
                raise QuizReload('正在切换章节页面')

        def wait_ready(timeout):
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                check_chapter()
                if completed():
                    return None
                frame = current_frame()
                if not frame and attempt.work_url and quiz_frame(frames(page)):
                    raise QuizReload('当前测验与原测验不一致')
                if frame:
                    if timed(frame):
                        raise PlaybackError('检测到考试或倒计时，请在学习通自行作答。')
                    rows = questions(frame)
                    if rows:
                        if not attempt.work_url:
                            attempt.work_url = frame.url
                        page.wait_for_timeout(300)
                        if frame.is_detached() or current_frame() != frame:
                            raise QuizReload('测验正在重新加载')
                        count = visible_question_count(frame)
                        if len(questions(frame)) != len(rows) or count not in (None, len(rows)):
                            raise QuizReload('题目数量还未稳定')
                        return frame
                page.wait_for_timeout(500)
            raise QuizReload('没有找到原测验的题目')

        tab_checked = False
        retries = 3
        for retry in range(retries + 1):
            try:
                check_chapter()
                if not tab_checked:
                    tab = None if current_frame() else visible_button(page, CHAPTER_TEST, TASK_TABS)
                    if tab is not None:
                        pages_before = set(context.pages)
                        tab.click(timeout=5000)
                        page.wait_for_timeout(500)
                        opened = [item for item in context.pages if item not in pages_before and not item.is_closed()]
                        if opened:
                            page = opened[-1]
                            page.wait_for_load_state('domcontentloaded', timeout=15000)
                        attempt = QuizAttempt(page.url)
                    tab_checked = True
                frame = wait_ready(10 if retry else 300)
                if frame is None:
                    report(success)
                    return
                quiz_url = frame.url
                diagnostics = {}
                filled, total = fill_quiz(frame, check_chapter, report, diagnostics=diagnostics, attempt=attempt)
                if not submit_tests:
                    report(f'参考答案已填写 {filled}/{total} 题。请在学习通核对、补全并提交。')
                    break
                report('正在核对测验答案和提交状态')
                submit_quiz(frame, quiz_url, total, active, completed, dialogs, diagnostics,
                            attempt=attempt, current_frame=current_frame, report=report)
                report(success)
                return
            except (QuizReload, Error) as error:
                if attempt.submitted:
                    report('已点击提交，正在核对学习通结果，不会重复交卷。')
                    break
                reason = str(error) if isinstance(error, QuizReload) else '浏览器暂时无法读取测验'
                if retry == retries:
                    report(f'{reason}，已重试 {retries} 次。请在学习通核对当前测验。')
                    break
                report(f'{reason}，正在重新定位同一份测验（{retry + 1}/{retries}）')
                page.wait_for_timeout(500 * (retry + 1))
            except QuizResultTimeout as error:
                raise PlaybackError(str(error)) from error
            except (QuizError, ValueError) as error:
                report(f'{error} 已停在当前测验。')
                break

        # A late result or a manual submission can still complete this chapter.
        deadline = time.monotonic() + 600
        while time.monotonic() < deadline:
            active()
            try:
                if completed():
                    report(success)
                    return
            except Error:
                pass
            page.wait_for_timeout(1500)
        raise PlaybackError('等待测验确认已超时。请在学习通核对提交记录，再继续本节。')

    def play_chapter(chapter, data):
        nonlocal page
        old_pages = set(context.pages)
        previous_test = chapter_test_page(page)
        previous_location = (page.url, [frame.url for frame in frames(page)])
        navigation_blocked = False

        def dismiss_dialog(dialog):
            nonlocal navigation_blocked
            navigation_blocked |= bool(NEXT_LOCKED.search(dialog.message))
            dialog.dismiss()

        with dialogs.route(dismiss_dialog):
            chapter.click(timeout=6000)
            page.wait_for_timeout(800)
        opened = [item for item in context.pages if item not in old_pages and not item.is_closed()]
        if opened:
            page = opened[-1]
            page.wait_for_load_state('domcontentloaded', timeout=15000)
        if official(page.url) and re.search(r'/(studentstudy|nodedetail)(?:/|$)', urlsplit(page.url).path):
            report('已打开官网播放页', chapterUrl=page.url)
        chosen_tab = False
        started = time.monotonic()
        deadline = started + 24
        found = None
        while time.monotonic() < deadline:
            active()
            if navigation_blocked or any(frame.get_by_text(NEXT_LOCKED).filter(visible=True).count() for frame in frames(page)):
                raise PlaybackError(f'学习通尚未解锁「{data["title"]}」。请在官网完成要求的前置任务后再继续。')
            found = video_on_page(page)
            if found:
                break
            current = matching_row(page, data)
            if current and current[1]['done']:
                report('这节已在官网标记完成，检查下一节')
                return
            visible_frames = [frame for frame in frames(page) if frame.locator('video:visible').count()]
            if visible_frames and all(task_finished(frame) for frame in visible_frames):
                complete_documents(page, data, active, report, stats)
                if fill_tests and (visible_button(page, CHAPTER_TEST, TASK_TABS) is not None or chapter_test_page(page)):
                    fill_chapter_test(data)
                report('当前视频已在官网标记完成，检查下一节')
                return
            if doc_frames_on_page(page) and time.monotonic() - started >= 3:
                break
            if not chosen_tab:
                tab = visible_button(page, VIDEO_TAB, TASK_TABS)
                if tab is not None:
                    tab.click(timeout=4000)
                    chosen_tab = True
                elif (
                    CHAPTER_TEST.fullmatch(data['title']) or chapter_test_page(page)
                ) and (not previous_test or previous_location != (page.url, [frame.url for frame in frames(page)])):
                    if fill_tests:
                        fill_chapter_test(data)
                        return
                    report('已跳过章节测试，正在查找下一节视频')
                    return True
            page.wait_for_timeout(500)
        if not found:
            complete_documents(page, data, active, report, stats)
            found = video_on_page(page)
            if not found and not chosen_tab:
                tab = visible_button(page, VIDEO_TAB, TASK_TABS)
                if tab is not None:
                    tab.click(timeout=4000)
                    chosen_tab = True
                    wait_video = time.monotonic() + 8
                    while time.monotonic() < wait_video:
                        active()
                        found = video_on_page(page)
                        if found:
                            break
                        page.wait_for_timeout(500)
        if not found:
            for frame in frames(page):
                scroll_frame_step(frame)
            page.wait_for_timeout(800)
            has_test = visible_button(page, CHAPTER_TEST, TASK_TABS) is not None or chapter_test_page(page)
            if fill_tests and has_test:
                fill_chapter_test(data)
                return
            report('本节已浏览文档/PPT或无视频任务，继续检查下一节')
            return has_test
        while found:
            frame, video = found
            stats['found'] += 1
            try:
                handle_video_quiz(frame, active, report)
            except QuizError as error:
                raise PlaybackError(str(error)) from error
            report('正在启动官网播放器')
            try:
                video.evaluate('v => { v.muted = true; }')
                big_play = frame.locator('.vjs-big-play-button:visible').first
                if big_play.is_visible() and video.evaluate('v => v.paused'):
                    big_play.click(timeout=3500)
                elif video.evaluate('v => v.paused && !v.ended'):
                    video.evaluate('v => v.play()')
            except Error:
                report('请在官网播放器点一次播放')
            last_position = -1
            last_movement = time.monotonic()
            last_report = 0.0
            next_resume = time.monotonic() + 7
            resume_attempts = 0
            confirmed = False
            chapter_done = False
            while True:
                active()
                try:
                    if handle_video_quiz(frame, active, report):
                        last_movement = time.monotonic()
                        next_resume = last_movement
                        resume_attempts = 0
                except QuizError as error:
                    raise PlaybackError(str(error)) from error
                if not frame.is_detached() and task_finished(frame):
                    confirmed = True
                    break
                match = matching_row(page, data)
                if match and match[1]['done']:
                    confirmed = True
                    chapter_done = True
                    break
                if frame.is_detached() or not video.count():
                    break
                state = video.evaluate('v => ({time:v.currentTime, duration:v.duration, ended:v.ended, paused:v.paused, error:!!v.error})')
                now = time.monotonic()
                if state['error']:
                    break
                if abs(state['time'] - last_position) > .15:
                    last_position = state['time']
                    last_movement = now
                    resume_attempts = 0
                if state['paused'] and not state['ended'] and now >= next_resume and resume_attempts < 3:
                    next_resume = now + 12
                    resume_attempts += 1
                    if not any(part.get_by_text(PLAYBACK_PROMPT).first.is_visible() for part in frames(page)):
                        control = frame.locator('.vjs-play-control.vjs-paused:visible,.vjs-big-play-button:visible').first
                        try:
                            if control.is_visible():
                                control.click(timeout=3000)
                            else:
                                video.evaluate('v => { v.muted = true; return v.play(); }')
                        except Error:
                            report('请在官网播放器点一次播放')
                if now - last_report >= 3:
                    duration = state['duration']
                    report('等待平台确认' if state['ended'] else '播放器已暂停' if state['paused'] else '官网视频播放中',
                           position=round(state['time']), duration=round(duration) if duration and math.isfinite(duration) else 0)
                    last_report = now
                if now - last_movement > (30 if state['ended'] else 45):
                    break
                page.wait_for_timeout(1000)
            if not confirmed:
                stats['unconfirmed'] += 1
                report('本节未获平台确认')
                raise PlaybackError('没有收到学习通的完成标记，已停在当前章节。请检查播放器或任务点。')
            stats['confirmed'] += 1
            report('学习通已确认视频任务完成')
            if chapter_done or (spec.get('limit') and stats['confirmed'] >= spec['limit']):
                break
            found = video_on_page(page)
        if not chapter_done:
            complete_documents(page, data, active, report, stats)
        has_test = visible_button(page, CHAPTER_TEST, TASK_TABS) is not None or chapter_test_page(page)
        if fill_tests and has_test and not chapter_done:
            fill_chapter_test(data)
            return
        return has_test

    try:
        report('正在打开学习通课程')
        catalog = directory()
        candidates = [item for _, item in catalog if not item['done']]
        stats['chapters'] = len(candidates)
        skipped_test = False
        for item in candidates:
            active()
            current_row = matching_row(page, item)
            if not current_row:
                page.goto(link, wait_until='domcontentloaded', timeout=25000)
                directory()
                current_row = matching_row(page, item)
            if not current_row:
                raise PlaybackError('找不到下一节，请重新打开课程目录。')
            chapter, current = current_row
            if not current['done']:
                if not fill_tests and CHAPTER_TEST.fullmatch(current['title']):
                    skipped_test = True
                    report('已跳过章节测试，正在查找下一节视频', chapter=current['title'], chapterUrl=None, position=0, duration=0)
                elif current['locked']:
                    if skipped_test:
                        raise PlaybackError(f'学习通尚未解锁「{current["title"]}」。请在官网查看需要先完成的任务。')
                else:
                    report('正在打开章节', chapter=current['title'], chapterUrl=None, position=0, duration=0)
                    skipped_test = play_chapter(chapter, current)
            stats['scanned'] += 1
            if spec.get('limit') and stats['confirmed'] >= spec['limit']:
                break
        report('本次播放结束' if candidates else '没有发现可继续的章节')
        emit({'type': 'done', **stats})
    finally:
        if not page.is_closed():
            pause(page)


def installed_browser():
    bundled = ROOT / '.runtime' / 'chromium' / 'chrome-win64' / 'chrome.exe'
    if bundled.is_file():
        return bundled
    for executable in ('Google/Chrome/Application/chrome.exe', 'Microsoft/Edge/Application/msedge.exe'):
        for location in ('ProgramFiles', 'ProgramFiles(x86)', 'LOCALAPPDATA'):
            base = os.environ.get(location)
            if base:
                candidate = Path(base) / executable
                if candidate.is_file():
                    return candidate
    return None


def main():
    commands = queue.Queue()
    stopped = threading.Event()
    closing = threading.Event()
    focus = threading.Event()

    def read_commands():
        for line in sys.stdin.buffer.raw:
            try:
                command = json.loads(line)
            except ValueError:
                continue
            if not isinstance(command, dict):
                continue
            if command.get('action') == 'stop':
                stopped.set()
            elif command.get('action') == 'focus':
                focus.set()
            else:
                commands.put(command)
        closing.set()
        stopped.set()
        commands.put(None)

    def emit(event):
        print(json.dumps(event, ensure_ascii=True), flush=True)

    threading.Thread(target=read_commands, daemon=True).start()
    with sync_playwright() as playwright:
        executable = installed_browser()
        options = {'executable_path': str(executable)} if executable else {}
        browser = playwright.chromium.launch(headless=False, args=['--mute-audio'], **options)
        context = browser.new_context()

        def check_player():
            if focus.is_set():
                focus.clear()
                if context.pages and not closing.is_set():
                    try:
                        context.pages[-1].bring_to_front()
                    except Error:
                        pass
            return stopped.is_set()

        opened = False
        try:
            with LearningDialogs(context).listen() as dialogs:
                while not closing.is_set():
                    try:
                        command = commands.get(timeout=0.25)
                    except queue.Empty:
                        check_player()
                        if context.pages:
                            context.pages[-1].wait_for_timeout(50)
                        elif opened or not browser.is_connected():
                            break
                        continue
                    if command is None:
                        break
                    response = {'type': 'response', 'id': command.get('id')}
                    action = command.get('action')
                    try:
                        if action == 'open':
                            if not context.pages:
                                page = context.new_page()
                                page.goto(HOME, wait_until='domcontentloaded', timeout=25000)
                            context.pages[-1].bring_to_front()
                            opened = True
                            response['result'] = True
                        elif not context.pages:
                            raise PlaybackError('学习通窗口已关闭。请断开连接后重新打开登录窗口。')
                        elif action == 'courses':
                            response['result'] = list_browser_courses(context.pages[-1], dialogs)
                        elif action == 'run':
                            run(context, command['spec'], emit, check_player, dialogs)
                            response['result'] = True
                        else:
                            raise PlaybackError('不支持的浏览器操作。')
                    except PlaybackError as error:
                        response['error'] = str(error)
                    except Error:
                        response['error'] = SESSION_MESSAGE if dialogs.warning else '学习通页面未能加载或发生变化，请查看当前学习通窗口。'
                    finally:
                        if action == 'run':
                            stopped.clear()
                    emit(response)
        finally:
            browser.close()


if __name__ == '__main__':
    main()

"""Answer visible player questions through the player's normal controls."""
import re
import time

from playwright.sync_api import Error

from AutoStudy.chapter_quiz import Question, QuizError, choice_indexes, local_solver, timed

PANELS = '.ans-videoquiz:visible, .tkTopic:visible:has(.ans-videoquiz-opts)'
CONTINUE = re.compile(r'^\s*继续(?:学习|观看|播放)\s*$')
WRONG = re.compile(r'答错|回答错误|答案错误|回答不正确|重新作答')


def panel(frame):
    if frame.is_detached():
        return None
    candidates = frame.locator(PANELS)
    # A .tkTopic can be nested inside .ans-videoquiz; keep its outer panel.
    nested = candidates.evaluate_all('nodes => nodes.map(n => nodes.some(p => p !== n && p.contains(n)))')
    outer = [candidates.nth(i) for i, duplicate in enumerate(nested) if not duplicate]
    return outer[0] if len(outer) == 1 else None


def read_question(root):
    stem = root.locator(
        '.ans-videoquiz-des:visible, .tkItem_title:visible, .ans-videoquiz-title:visible, '
        '.ans-videoquiz-tit:visible, .videoquiz-title:visible'
    ).first
    if not stem.count():
        return None
    text = stem.inner_text().strip()
    if len(text) > 4000 or not (text or stem.locator('img:visible').count()):
        return None
    rows = root.locator('.ans-videoquiz-opts li:visible, li.ans-videoquiz-opt:visible')
    if not rows.count():
        rows = root.locator('.ans-videoquiz-opt label:visible, .ans-videoquiz-opts label:visible')
    if not 2 <= rows.count() <= 26:
        return None
    controls, options, values, kinds = [], [], [], []
    for row in rows.all():
        inputs = row.locator('input[type=radio]:enabled, input[type=checkbox]:enabled')
        if inputs.count() != 1:
            return None
        field = inputs.first
        label = row.locator('label:visible').first
        target = field if field.is_visible() else label if label.count() else row
        option = row.inner_text().strip()
        if not option and not row.locator('img:visible').count():
            return None
        controls.append(target)
        options.append(option or '图片选项')
        values.append(field.is_checked())
        kinds.append(field.get_attribute('type').lower())
    if len(set(kinds)) != 1:
        return None
    multiple = kinds[0] == 'checkbox'
    image = root.evaluate(r"""el => [...el.querySelectorAll('img, .fontLabel')].some(n =>
        n.getClientRects().length && (n.tagName === 'IMG' || /cxsecret/i.test(getComputedStyle(n).fontFamily))) ||
        /[\uE000-\uF8FF]/.test(el.innerText)""")
    return Question({
        '题干': text, '题型': '多选' if multiple else '单选或判断', '选项': options,
        '选项字母': [chr(65 + i) for i in range(len(options))], '输入框数': len(controls),
    }, controls, image, any(values) if multiple else sum(values) == 1, values)


def submit_button(root):
    return root.locator('#videoquiz-submit:visible, .ans-videoquiz-submit:visible').filter(
        has_text=re.compile(r'^\s*(?:提交|提交答案|确认|确定)\s*$')
    )


def continue_button(root):
    return root.locator('.ans-videoquiz-continue:visible').or_(
        root.locator('a:visible, button:visible, [role=button]:visible').filter(has_text=CONTINUE)
    )


def handle_video_quiz(frame, active, report, solve=None, timeout=600):
    """Wait outside the playback watchdog until the player releases its question.

    An unchanged question is submitted at most once. Unsupported questions or a
    rejected answer stay visible for the user; no overlay or completion is faked.
    """
    root = panel(frame)
    if root is None:
        return False
    deadline = time.monotonic() + timeout
    attempted = set()
    continued = False
    waiting_reason = None
    last_message = None

    def status(message):
        nonlocal last_message
        if message != last_message:
            report(message)
            last_message = message

    while time.monotonic() < deadline:
        active()
        root = panel(frame)
        if root is None:
            report('视频弹题已结束，继续静音播放')
            return True
        if timed(root):
            raise QuizError('视频弹窗包含考试提示，请在学习通自行作答。')
        controls = continue_button(root)
        if controls.count() == 1 and controls.is_enabled() and not submit_button(root).count() and not continued:
            active()
            controls.click(timeout=3000)
            continued = True
            frame.page.wait_for_timeout(300)
            continue

        topics = root.locator('.tkTopic:visible')
        roots = topics.all() if topics.count() else [root]
        entries = [read_question(topic) for topic in roots]
        identity = repr([entry.description if entry else None for entry in entries])
        if continued and all(entries) and identity not in attempted:
            continued = False
        if continued:
            status('等待学习通关闭视频弹题')
        elif identity in attempted:
            rejected = root.locator('#spanNot:visible, #spanNotBack:visible, #spanNotBackPoint:visible').count()
            if rejected or root.get_by_text(WRONG).filter(visible=True).count():
                status('学习通未接受视频题答案，请在播放器里核对后作答；答完会继续播放。')
            else:
                status(waiting_reason or '等待学习通确认视频题；若题目仍在，请在播放器里检查。')
        else:
            attempted.add(identity)
            waiting_reason = None
            try:
                if not entries or any(entry is None for entry in entries):
                    raise QuizError('视频题的题干或选项未识别')
                for topic, entry in zip(roots, entries):
                    if entry.complete:
                        continue
                    status('本机 AI 正在回答视频中的选择题')
                    solve = solve or local_solver()
                    screenshot = topic.screenshot(timeout=5000, scale='css') if entry.image else None
                    answers = solve([dict(entry.description, 已填写=[])], screenshot)
                    active()
                    if frame.is_detached() or not root.is_visible():
                        break
                    current = read_question(topic)
                    if current and current.description == entry.description and current.complete:
                        continue
                    if not current or current.description != entry.description or current.values != entry.values:
                        raise QuizError('解题时视频题发生变化')
                    indexes = choice_indexes(answers[0], current.description) if (
                        isinstance(answers, list) and len(answers) == 1 and isinstance(answers[0], list)
                    ) else []
                    if not indexes and current.controls:
                        indexes = [0]
                    if not indexes:
                        raise QuizError('本机 AI 未给出可用的视频题答案')
                    for index in indexes:
                        active()
                        current.controls[index].click(timeout=3000)
                    expected = [i in indexes for i in range(len(current.controls))]
                    current = read_question(topic)
                    if not current or current.description != entry.description or current.values != expected:
                        raise QuizError('播放器未确认选中的答案')
                active()
                if frame.is_detached() or not root.is_visible():
                    continue
                current = [read_question(topic) for topic in roots]
                if any(not entry or not entry.complete for entry in current):
                    raise QuizError('视频题尚未答完整')
                if [entry.description for entry in current] != [entry.description for entry in entries]:
                    raise QuizError('提交前视频题发生变化')
                submit = submit_button(root)
                if submit.count() != 1 or not submit.is_enabled():
                    raise QuizError('未找到唯一可用的视频题提交按钮')
                submit.click(timeout=3000)
                status('视频题已提交，等待学习通继续播放')
            except (QuizError, ValueError) as error:
                waiting_reason = f'{error}。请在播放器里作答；答完会继续播放。'
                status(waiting_reason)
            except Error:
                if frame.is_detached():
                    return True
                status('视频题页面发生变化，等待播放器确认。')
        frame.page.wait_for_timeout(500)
    raise QuizError('视频题等待已结束，请在学习通作答后重新开始。')

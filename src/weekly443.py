"""One local calendar week of saved learning activity and practice suggestions."""
from datetime import date, timedelta
from typing import NamedTuple

import today
import trends442


class Week(NamedTuple):
    start: date
    end: date
    today: date
    activity: today.Report
    trends: trends442.Report
    active_days: int
    suggestions: tuple[str, ...]
    empty: bool
    target: trends442.Target | None


def bounds(day, now):
    if type(day) is not date or type(now) is not date or day > now:
        raise ValueError('周报日期无效')
    start = day - timedelta(days=day.weekday())
    return start, start + timedelta(days=min(6, (now-start).days))


def _practice(trends, empty):
    """Only the first suggestion has a shortcut. Keep the exact target for revalidation."""
    if empty:
        return ('先试听一段喜欢的节目，试着说出一句的大意。', '再对照原文，用「听懂自评」记录听懂程度。'), None

    word = next((w for w in trends.words if w.difficult), None)
    heard = next((s for s in trends.sentences if s.grade in (0, 1) and s.item), None)
    choices = []
    if word:
        choices.append(('遮住常忘词的释义，读原句回想词义，再核对。', word))
    if heard:
        choices.append(('再听一遍自评较低的句子，先说大意再看原文。', heard))
    if not word and trends.words:
        choices.append(('从低分词中选一个，回想原句里的意思，再造一句。', trends.words[0]))
    if not heard:
        card = next((s for s in trends.sentences if s.card), None)
        if card:
            choices.append(('遮住译文说出难句的大意，再对照原文核对。', card))
    tips = [text for text, _ in choices]
    if len(tips) < 2:
        if not trends.total.rated:
            tips.append('选一句台词盲听，再用「听懂自评」记录听懂程度。')
        else:
            tips.append('换一段新台词，先听后复述，再对照原文。')
    return tuple(tips), choices[0][1] if choices else None


def summary(home, day, now, *, db_path=None, cancel=None):
    start, end = bounds(day, now)
    if cancel and cancel.is_set():
        return None
    activity = today.summary_range(home, start, end, db_path=db_path)
    if cancel and cancel.is_set():
        return None
    trends = trends442.summary(home, end, start=start, db_path=db_path, cancel=cancel)
    if trends is None or cancel and cancel.is_set():
        return None

    # Manual marks have no timestamp and cannot establish when a sentence was difficult.
    trends = trends._replace(sentences=tuple(s for s in trends.sentences if s.low or s.grade in (0, 1)))
    active = sum(d.seconds is not None or d.attempts > 0 for d in activity.days.values())
    empty = not (active or activity.total.marks or trends.total.rated)
    tips, target = _practice(trends, empty)
    return Week(start, end, now, activity, trends, active, tips, empty, target)

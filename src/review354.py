"""Per-example scheduling and local review history for existing collection databases."""
from datetime import date, datetime, timedelta
from examples352 import norm, word_key

GRADES = ('忘记了', '有点难', '记住了', '很简单')
FILTERS = ('全部收藏', '生词本', '收藏句子', '今日复习', '待加强', '已掌握')


def schedule(days, grade):
    """Return the new interval in days and the exact delay in seconds."""
    if grade not in range(4):
        raise ValueError('未知复习评价')
    if grade == 0:
        return 0, 600
    old = max(0, days)
    interval = (0, max(1, round(old*1.2)), max(2, old*2), max(4, old*3))[grade]
    interval = min(90, interval)
    return interval, interval*86400


def delay_text(days, seconds):
    return f'{days} 天' if days else f'{seconds//60} 分钟'


def when(due, now):
    if due <= now:
        return '现在可复习'
    return datetime.fromtimestamp(due).strftime('%m 月 %d 日  %H:%M')


def log_exists(db):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='reviews354'").fetchone()


def grade_card(db, card_id, grade, now):
    with db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute('SELECT days FROM cards WHERE id=?', (card_id,)).fetchone()
        if row is None:
            raise ValueError('收藏已变更，请刷新')
        days, delay = schedule(row[0], grade)
        db.execute("""CREATE TABLE IF NOT EXISTS reviews354(
            card INTEGER, at INTEGER NOT NULL, grade INTEGER NOT NULL,
            previous INTEGER NOT NULL, days INTEGER NOT NULL)""")
        db.execute('CREATE INDEX IF NOT EXISTS history354 ON reviews354(card,at)')
        db.execute('INSERT INTO reviews354 VALUES(?,?,?,?,?)', (card_id, now, grade, row[0], days))
        db.execute('UPDATE cards SET days=?,due=? WHERE id=?', (days, now+delay, card_id))
    return delay_text(days, delay)


def remove_card(db, card_id):
    with db:
        if log_exists(db):
            # Keep anonymous activity counts. A reused SQLite id must not inherit old reviews.
            db.execute('UPDATE reviews354 SET card=NULL WHERE card=?', (card_id,))
        db.execute('DELETE FROM cards WHERE id=?', (card_id,))


def history(db, card_id):
    if not log_exists(db):
        return []
    return db.execute('SELECT at,grade,days FROM reviews354 WHERE card=? ORDER BY at DESC,rowid DESC LIMIT 5',
                      (card_id,)).fetchall()


def stats(db, today=None):
    today = today or date.today()
    counts = {}
    if log_exists(db):
        for day, count in db.execute("""SELECT date(at,'unixepoch','localtime'),count(*)
                FROM reviews354 GROUP BY 1"""):
            counts[date.fromisoformat(day)] = count
    week = [counts.get(today-timedelta(days=i), 0) for i in range(6,-1,-1)]
    streak = 0
    while today-timedelta(days=streak) in counts:
        streak += 1
    return week, streak, sum(counts.values())


def entries(db):
    # Avoid loading audio blobs or long explanations into the list.
    return db.execute("""SELECT id,lesson,source,a,line,zh,word,kana,base,pos,meaning,days,due
        FROM cards ORDER BY due,id DESC""").fetchall()


def key(card):
    return word_key(card['word'], card['base'], card['pos']) if card['word'] else ''


def groups(rows):
    result = {}
    for row in rows:
        lemma = key(row)
        if lemma:
            result.setdefault(lemma, []).append(row)
    return result


def matches(rows, mode, query, now):
    needle = norm(query)
    seen = set()
    for row in rows:
        if mode == 1 and not row['word'] or mode == 2 and row['word']:
            continue
        if mode == 3 and row['due'] > now:
            continue
        if mode == 4 and (row['days'] or not row['due']):
            continue
        if mode == 5 and row['days'] < 8:
            continue
        if needle and needle not in norm(' '.join(row[x] or '' for x in (
                'word','kana','base','meaning','line','zh'))):
            continue
        if mode == 1:
            lemma = key(row)
            if lemma in seen:
                continue
            seen.add(lemma)
        yield row

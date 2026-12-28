"""Explicit allowlist for local learning archives. Never walk the application profile."""
from datetime import datetime
import json
from pathlib import Path
import re
import shutil
import sqlite3
import tempfile
import wave
import zipfile

from today import FILE as ACTIVITY, validate_activity
from courses import valid_lines
from notes355 import valid_record
from ai_usage362 import FILE as AI_USAGE, validate as validate_ai_usage
QUESTIONS = 'questions362.json'


def validate_questions(data):
    if not isinstance(data, dict):
        raise ValueError('追问记录损坏')
    for key, entries in data.items():
        if not isinstance(key, str) or not isinstance(entries, list) or len(entries) > 30:
            raise ValueError('追问记录损坏')
        for entry in entries:
            if not isinstance(entry, dict) or not all(isinstance(entry.get(k, ''), str)
                                                      for k in ('at', 'level', 'question', 'answer')):
                raise ValueError('追问记录损坏')
            if entry.get('tokens') is not None and (type(entry['tokens']) is not int or entry['tokens'] < 0):
                raise ValueError('追问用量损坏')

FORMAT = b'HoshiRadio-learning-3.5'
META = 'HoshiRadio.txt'
DB = '收藏.sqlite3'
VOCAB = '自定义词库.tsv'
CACHE = re.compile(r'lessons/[a-f0-9]{20}/(?:audio\.wav|offset32\.txt|'
                   r'(?:turbo10|timeline351|edits|ocr-(?:precise-)?[0-9.]+|course35|notebook35|context35|questions362)\.json)')


def allowed(name):
    return name in (DB, VOCAB, ACTIVITY, AI_USAGE) or bool(CACHE.fullmatch(name))


def backup(home, target, *, allow_empty=False):
    if target.suffix.lower() != '.zip':
        raise ValueError('请指定 ZIP 文件')
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        output = Path(tmp)/'backup.zip'
        with zipfile.ZipFile(output, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=1) as z:
            z.writestr(META, FORMAT)
            for p in [home/DB, home/ACTIVITY, home/AI_USAGE, home/VOCAB, *(home/'lessons').glob('*/*')]:
                name = p.relative_to(home).as_posix()
                if not allowed(name) or not p.is_file():
                    continue
                if p.resolve() != home.resolve()/name:
                    raise ValueError('备份范围内包含外部链接')
                if name in (DB, ACTIVITY, AI_USAGE):
                    # Include committed pages in WAL mode.
                    source = sqlite3.connect(p.as_uri()+'?mode=ro', uri=True)
                    dest = sqlite3.connect(Path(tmp)/name)
                    try:
                        source.backup(dest)
                    finally:
                        source.close()
                        dest.close()
                    p = Path(tmp)/name
                z.write(p, name)
        with zipfile.ZipFile(output) as z:
            if not allow_empty and len(z.namelist())==1:
                raise ValueError('暂无可备份的学习数据')
            if z.testzip():
                raise ValueError('备份校验失败')
        output.replace(target)


def validate(path):
    if path.name in (DB, ACTIVITY, AI_USAGE):
        db = sqlite3.connect(path.as_uri()+'?mode=ro&immutable=1', uri=True)
        try:
            db.execute('PRAGMA trusted_schema=OFF')
            if db.execute('PRAGMA quick_check').fetchone()[0] != 'ok':
                raise ValueError('学习数据库损坏')
            if path.name == ACTIVITY:
                return validate_activity(db)
            if path.name == AI_USAGE:
                return validate_ai_usage(db)
            from sentences import validate as validate_sentences
            from rounds413 import validate as validate_round
            validate_sentences(db)
            validate_round(db)
            db.execute('SELECT id,lesson,source,a,b,line,zh,note,word,kana,base,pos,meaning,sound,due,days FROM cards LIMIT 0')
        finally:
            db.close()
    elif path.suffix == '.json':
        data = json.loads(path.read_text('utf8'))
        if path.name == 'turbo10.json':
            if not isinstance(data, list) or not valid_lines(data):
                raise ValueError('台词已损坏')
        elif path.name.startswith('ocr-'):
            if not isinstance(data, list) or not all(isinstance(s, str) for s in data):
                raise ValueError('字幕已损坏')
        elif not isinstance(data, dict):
            raise ValueError('记录已损坏')
        elif path.name == 'timeline351.json':
            from captions351 import validate
            validate(data)
        elif path.name == 'course35.json':
            crop = data.get('crop351', [0, 0, 1, 1])
            if not (isinstance(crop, list) and len(crop) == 4
                    and all(type(x) in (int, float) for x in crop)
                    and 0 <= crop[0] < crop[2] <= 1 and 0 <= crop[1] < crop[3] <= 1):
                raise ValueError('字幕区域无效')
            source = data.get('source', '')
            if source and (not Path(source).is_absolute() or source.startswith(('\\', '//'))):
                raise ValueError('原片路径无效')
            for key in ('title','source','speed','ocr','group','tag'):
                if key in data and not isinstance(data[key], str):
                    raise ValueError('节目资料无效')
            for key in ('updated','position','row','volume'):
                if key in data and (not isinstance(data[key], (int,float)) or not 0 <= data[key] < 1e13):
                    raise ValueError('节目进度无效')
            if any(key in data and type(data[key]) is not bool for key in ('clean','audio','pin','updated_by_user')):
                raise ValueError('节目属性无效')
            if not isinstance(data.get('learned',[]),list) or not all(isinstance(key,str) for key in data.get('learned',[])):
                raise ValueError('已学标记无效')
        elif path.name == 'edits.json' and not all(isinstance(s, str) for s in data.values()):
            raise ValueError('校正内容无效')
        elif path.name == 'notebook35.json' and not all(valid_record(v) for v in data.values()):
            raise ValueError('讲解数据无效')
        elif path.name == QUESTIONS:
            validate_questions(data)
    elif path.name == 'audio.wav':
        with wave.open(str(path)) as f:
            if f.getframerate()!=16000 or f.getnchannels()!=1 or f.getsampwidth()!=2:
                raise ValueError('音频缓存格式错误')
    elif path.name == 'offset32.txt':
        if not -60 <= float(path.read_text('ascii')) <= 60:
            raise ValueError('偏移无效')
    else:
        path.read_text('utf-8-sig')


def restore(home, source):
    if any((home/(name+s)).exists() for name in (DB,ACTIVITY,AI_USAGE) for s in ('-wal','-shm','-journal')):
        raise ValueError('请先关闭其他正在使用学习数据库的窗口')
    with tempfile.TemporaryDirectory(dir=home) as tmp:
        folder = Path(tmp)
        with zipfile.ZipFile(source) as z:
            names = z.namelist()
            if (META not in names or len(names) != len(set(names)) or len(names) < 2
                    or any(n != META and not allowed(n) for n in names)
                    or z.getinfo(META).file_size != len(FORMAT) or z.read(META) != FORMAT):
                raise ValueError('请选择本程序导出的学习备份')
            names.remove(META)
            if sum(i.file_size for i in z.infolist()) >= shutil.disk_usage(home).free:
                raise ValueError('磁盘空间不足')
            for name in names:
                path = folder/name
                if (home/name).resolve() != home.resolve()/name:
                    raise ValueError('目标为外部链接')
                path.parent.mkdir(parents=True, exist_ok=True)
                with z.open(name) as f, path.open('xb') as out:
                    shutil.copyfileobj(f, out)
                validate(path)
        dest = home/'学习备份'
        dest.mkdir(exist_ok=True)
        safety = dest/datetime.now().strftime('恢复前-%Y%m%d-%H%M%S-%f.zip')
        backup(home, safety, allow_empty=True)
        applied = []
        try:
            for name in names:
                target = home/name
                target.parent.mkdir(parents=True, exist_ok=True)
                (folder/name).replace(target)
                applied.append(name)
        except OSError:
            with zipfile.ZipFile(safety) as z:
                for name in reversed(applied):
                    if name in z.namelist():
                        z.extract(name, home)
                    else:
                        (home/name).unlink(missing_ok=True)
            raise
    return safety

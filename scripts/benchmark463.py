"""Compare trusted Windows source trees using one generated, offline library.

Run with the project's Python. --baseline points to the older source checkout.
Each run times a fresh Python process through a rendered guest home page.
File generation, OS cache resets, frozen app packaging and resource setup are
outside the measurement. The library timings end when the first grid is ready.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import statistics
import subprocess
import sys
import tempfile
from time import perf_counter, sleep
import wave


ROOT = Path(__file__).resolve().parents[1]
ROWS = 60
QUERY = '星空'


def generate(home, count):
    for number in range(count):
        folder = home / 'lessons' / f'{number:020x}'
        folder.mkdir(parents=True)
        info = dict(title=f'練習番組 {number:03d}', updated=1700000000 + number, audio=True,
                    tag=f'分類 {number % 7}', ocr='ocr-0.7.json')
        lines = []
        for i in range(ROWS):
            word = QUERY if number % 5 == 0 and i == number % ROWS else '景色'
            lines.append([i / 2, (i + 1) / 2, f'第{number}回、{i}番の{word}を見てください。', False])
        for name, obj in [('course35', info), ('turbo10', lines),
                          ('ocr-0.7', [f'第{i}句。' for i in range(ROWS)])]:
            (folder / (name + '.json')).write_text(json.dumps(obj, ensure_ascii=False), encoding='utf8')
        with wave.open(str(folder / 'audio.wav'), 'wb') as out:
            out.setparams((1, 2, 16000, 0, 'NONE', ''))
            # Equal durations exercise PCM grouping. Samples distinguish episodes and seconds.
            for second in range(ROWS // 2):
                pair = (number + 1).to_bytes(2, 'little') + second.to_bytes(2, 'little')
                out.writeframesraw(pair * 8000)


def manifest(home):
    result = {}
    for path in (home / 'lessons').glob('*/*'):
        st = path.stat()
        result[path] = (st.st_size, st.st_mtime_ns)
    return result


def measure(home, count, started):
    from threading import Event
    import recording
    recording.HOME = home
    import Hasu
    import examples352
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QPushButton, QScrollArea

    app = Hasu.QApplication([])
    w = Hasu.Window(study_home=home, startup=False)
    w.setAttribute(Qt.WA_DontShowOnScreen)
    w.resize(1200, 760)
    w.audio.setMuted(True)
    w.show()
    s = w.shelf
    timings = {}

    def finish(label, since, ready):
        while True:
            app.processEvents()
            if ready():
                break
            if perf_counter() - since > 90:
                raise RuntimeError(label)
            sleep(.002)
        # Render only the visible main window, including the viewport of the active page.
        if w.grab().isNull():
            raise RuntimeError('paint')
        timings[label] = round((perf_counter() - since) * 1000, 2)

    def library(label):
        since = perf_counter()
        w.nav['library'].click()
        finish(label, since, lambda: w.current_page() == 'library' and s.cards.count() > 0
               and s.count.text() == str(count) and s.columns == s.ncols())
        return [(e['folder'].name, e['title'], e['count'], e['length']) for e in s.entries]

    def search(label):
        since = perf_counter()
        s.text.returnPressed.emit()
        finish(label, since, lambda: s.stop_btn.isHidden())
        if s.hits.count() != count // 5 or len(s.result_set) != s.hits.count():
            raise RuntimeError('hit count')
        return [(h.entry['folder'].name, h.index, h.start, h.end, h.text, h.zh, h.kind)
                for h in s.result_set]

    finish('startup', started, lambda: w.current_page() == 'home' and len(w.today.entries) == count)
    recent = [e['folder'].name for e in w.today.entries]
    titles = library('library')
    numbers = range(count - 1, -1, -1)
    expected = [f'{n:020x}' for n in numbers]
    if recent != expected or [row[0] for row in titles] != expected:
        raise RuntimeError('order')
    since = perf_counter()
    w.nav['search'].click()
    finish('search_page', since, lambda: w.current_page() == 'search' and s.program.count() == count + 1)
    s.scope.setCurrentIndex(1)
    s.forms.setChecked(False)
    s.text.setText(QUERY)
    hits = search('first_search')
    if hits != search('repeat_search'):
        raise RuntimeError('repeat search')
    positions = [(f'{n:020x}', n % ROWS) for n in numbers if n % 5 == 0]
    if [(h[0], h[1]) for h in hits] != positions:
        raise RuntimeError('positions')
    for hit in (s.result_set[0], s.result_set[-1]):
        examples352.validate(hit, w.db_path, location=True)
        if not examples352.clip(hit, w.db_path).startswith(b'RIFF'):
            raise RuntimeError('preview')
    if titles != library('reopen_library'):
        raise RuntimeError('reopen')
    # A small first grid must still make the last episode reachable.
    scroll = s.findChild(QScrollArea)
    bar = scroll.verticalScrollBar()
    bar.setValue(bar.maximum())
    for _ in range(200):
        app.processEvents()
        if s.cards.count():
            tile = s.cards.itemAt(s.cards.count() - 1).widget()
            if any(b.toolTip() == titles[-1][1] and not b.visibleRegion().isEmpty()
                   for b in tile.findChildren(QPushButton)):
                break
        sleep(.005)
    else:
        raise RuntimeError('last program')
    other = home / 'profiles365' / ('a' * 32) / w.db_path.name
    if list(examples352.search(s.entries, QUERY, False, Event(), 1, db_path=other, index=s.search_index)):
        raise RuntimeError('library isolation')
    if not w.close():
        raise RuntimeError('close')
    signature = hashlib.sha256(json.dumps([titles, hits]).encode()).hexdigest()
    return {'ms': timings, 'signature': signature}


def run(root, home, count):
    # Only the parent creates the working directory. No user-supplied library path.
    command = [sys.executable, '-I', '-B', '-X', 'utf8', '-c',
               'import json,runpy,sys; from pathlib import Path; '
               'sys.path.insert(0,sys.argv[2]); measure=runpy.run_path(sys.argv[1])["measure"]; '
               'print(json.dumps(measure(Path.cwd(),int(sys.argv[3]),float(sys.argv[4]))))',
               str(Path(__file__).resolve()), str(root / 'src'), str(count)]
    env = dict(os.environ, LOCALAPPDATA=str(home), QT_QPA_PLATFORM='windows', QT_SCALE_FACTOR='1')
    child = subprocess.run([*command, str(perf_counter())], env=env, cwd=home, timeout=180,
                           capture_output=True, stdin=subprocess.DEVNULL)
    if child.returncode:
        raise RuntimeError('benchmark failed')
    return json.loads(child.stdout)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--baseline', type=Path, help='trusted older source tree')
    parser.add_argument('--smoke', action='store_true', help='one quick check with 20 episodes')
    args = parser.parse_args()
    if sys.platform != 'win32':
        parser.error('Windows required')
    roots = {'candidate': ROOT}
    if args.baseline:
        roots = {'baseline': args.baseline.resolve(), **roots}
    if not all((p / 'src' / 'Hasu.py').is_file() for p in roots.values()):
        parser.error('source tree missing')
    count, rounds = (20, 1) if args.smoke else (500, 3)
    samples = {label: [] for label in roots}
    signature = None
    with tempfile.TemporaryDirectory(prefix='radio463-') as tmp:
        home = Path(tmp).resolve()
        generate(home, count)
        original = manifest(home)
        for i in range(rounds):
            for label in reversed(roots) if i % 2 else roots:
                result = run(roots[label], home, count)
                if manifest(home) != original:
                    raise RuntimeError('modified library')
                if signature and signature != result['signature']:
                    raise RuntimeError('different results')
                signature = result['signature']
                samples[label].append(result['ms'])
    median = {label: {k: statistics.median(row[k] for row in runs) for k in runs[0]}
              for label, runs in samples.items()}
    print(json.dumps(dict(episodes=count, rows_per_episode=ROWS, hits=count // 5, rounds=rounds,
                          signature=signature, median_ms=median, samples_ms=samples), indent=2))


if __name__ == '__main__':
    try:
        main()
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError):
        sys.exit('Benchmark incomplete. Check the environment and compare the same search results.')

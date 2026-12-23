"""Media naming without changing an existing file or its 3.x cache identity."""
import json
from pathlib import Path
import re
from urllib.parse import urlencode, urlsplit, parse_qs
from urllib.request import Request, urlopen

BV = r'BV[0-9a-zA-Z]{10}'
YT = r'[a-zA-Z0-9_-]{11}'


def clean(text):
    if not isinstance(text, str):
        return ''
    return ' '.join(re.sub(r'[\x00-\x1f\u202a-\u202e\u2066-\u2069]', ' ', text).split())[:400]


def bili_title(state, part):
    title = clean(state.get('title'))
    if not title or re.fullmatch(BV, title):
        return ''
    if part > 1 or state.get('multiple'):
        section = clean(state.get('section'))
        title += f' · P{part}' + (' ' + section if section and section != title else '')
    return title


def candidate(directory, title):
    """A Windows-safe name, preserving the original title in media metadata."""
    stem = re.sub(r'[<>:"/\\|?*]', '_', clean(title)).strip(' .')
    if not stem:
        stem = '视频'
    if re.fullmatch(r'(?i)(con|prn|aux|nul|com[1-9]|lpt[1-9])(\..*)?', stem):
        stem = '_' + stem
    budget = max(12, min(160, 237 - len(str(directory).encode('utf-16-le'))//2))
    stem = stem.encode('utf-16-le')[:budget*2].decode('utf-16-le','ignore').rstrip(' .') or '视频'
    path = directory/(stem+'.mp4')
    n = 2
    while path.exists():
        path = directory/f'{stem} ({n}).mp4'
        n += 1
    return path


def reference(stem):
    match = re.fullmatch(fr'({BV})(?:-P(\d+))?(?:-(?:最高|\d+P\w*|4K|8K|HDR|杜比视界|Q\d+))?(?:-\d+)?', stem)
    if match:
        return 'bili', match[1], int(match[2] or 1)
    # Avoid sending arbitrary 11-character filenames for title lookup.
    match = re.fullmatch(fr'(?i)(?:youtube[ _-]+({YT})|\[({YT})\])', stem)
    if match:
        return 'youtube', match[1] or match[2], 1
    return None


def platform_title(ref):
    """Only look up an explicit public media ID on its original platform."""
    platform, code, part = ref
    if platform == 'bili' and re.fullmatch(BV,code):
        # Use the same public player page as guest downloads, without the login profile.
        from bili_session import edge
        try:
            with edge() as page:
                page.goto(f'https://www.bilibili.com/video/{code}/?p={part}',
                          wait_until='domcontentloaded', timeout=20000)
                for _ in range(12):
                    if urlsplit(page.url).hostname not in ('www.bilibili.com','m.bilibili.com'):
                        break
                    name=online_audio_title(page)
                    if name:
                        return name
                    page.wait_for_timeout(350)
        except Exception:
            pass
        return ''
    elif platform == 'youtube' and re.fullmatch(YT,code):
        url = 'https://www.youtube.com/oembed?' + urlencode({
            'url':'https://www.youtube.com/watch?v='+code, 'format':'json'})
    else:
        return ''
    try:
        with urlopen(Request(url,headers={'User-Agent':'Mozilla/5.0','Accept':'application/json'}),timeout=6) as response:
            doc = json.loads(response.read(2_000_000))
        return clean(doc.get('title'))
    except (ValueError,OSError,TypeError,AttributeError):
        return ''


def local_title(path):
    """Read downloader sidecars and container metadata locally, without loading URLs."""
    import av
    path = Path(path)
    sidecar = path.with_suffix('.info.json')
    try:
        if sidecar.stat().st_size <= 8_000_000:
            data = json.loads(sidecar.read_text('utf-8-sig'))
            name = clean(data.get('title'))
            if name and not reference(name):
                return name
    except (OSError,ValueError,AttributeError):
        pass
    try:
        with av.open(str(path),options={'protocol_whitelist':'file'}) as media:
            for key, value in media.metadata.items():
                title = clean(value)
                if key.lower()=='title' and title and not reference(title):
                    return title
    except (OSError, ValueError, av.error.FFmpegError):
        pass
    match = re.fullmatch(fr'(.+?)\s*\[({YT}|{BV})\]',path.stem)
    return clean(match[1]) if match else ''


def online_audio_title(page):
    try:
        part = int(parse_qs(urlsplit(page.url).query).get('p',['1'])[0])
        state = page.evaluate("""p=>{
            const v=window.__INITIAL_STATE__?.videoData;
            return {title:v?.title||document.querySelector('h1')?.innerText,
                    section:v?.pages?.find(x=>x.page===p)?.part,multiple:v?.pages?.length>1};
        }""",part)
        return bili_title(state,part)
    except Exception:
        return ''

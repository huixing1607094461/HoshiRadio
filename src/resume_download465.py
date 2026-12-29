"""Opt-in recovery of interrupted transfers, separate from the live queue."""
import os
import re
import secrets
from urllib.parse import urlsplit

import appearance450 as local
import taskstore465 as store
from download import BILI, TIERS, parse_link
from downloads455 import directory, video_name
from recording import public_url
from resume353 import stamp


def marker(job):
    return 'download-' + stamp([job.url, job.quality, job.dest.name])


def remember(host, job):
    """Store a canonical public video page or a digest, never a direct URL."""
    try:
        page = public_url(job.url) if urlsplit(job.url).hostname in BILI else ''
        data = dict(page=page, target=job.dest.name, quality=job.quality, mode=job.mode,
                    auto=job.auto_name, batch=job.batch, stage=job.stage)
        if not store.put(host.study_home, marker(job), data):
            host.status.setText('未能保存下载恢复记录。退出后可能需要重新输入链接。')
    except (ValueError, OSError):
        host.status.setText('未能核实下载来源。')


def _restore(host, key, data):
    from tasks353 import Transfer
    if set(data) != {'page', 'target', 'quality', 'mode', 'auto', 'batch', 'stage'}:
        raise ValueError
    name, page, quality = data['target'], data['page'], data['quality']
    stage = data['stage']
    if (type(quality) is not int or quality not in {0, *TIERS}
            or type(data['mode']) is not int or data['mode'] not in (0, 1, 2)
            or not isinstance(page, str) or not isinstance(name, str) or name != video_name(name)
            or not re.fullmatch('(?:[a-f0-9]{24})?', stage)
            or type(data['batch']) is not bool or type(data['auto']) is not bool):
        raise ValueError
    if page:
        if public_url(page) != page:
            raise ValueError
        url = page
    else:
        dialog = host.task_dialog
        text = dialog.links.toPlainText().strip() if dialog else ''
        if not text or len(text.splitlines()) != 1:
            raise LookupError
        try:
            url = parse_link(text)[0]
        except ValueError as error:
            raise LookupError from error
    from downloads455 import DOWNLOADS
    folder = host.study_home / DOWNLOADS
    if os.path.lexists(folder):
        directory(host.study_home)
    dest = folder / name
    job = Transfer(url, dest, quality, data['mode'], data['auto'], batch=data['batch'], stage=stage)
    if marker(job) != key:
        raise LookupError
    return job


def _parts(job):
    from download import staging_id
    root = job.dest.parent / ('.hoshi-part-' + staging_id(job.url, job.quality, job.stage))
    if not os.path.lexists(root):
        return 0
    with local._directory(root):
        files = {p.name: local._stamp(local._info(p))[2] for p in root.iterdir()}
        pairs = (('video.m4s', 'video.resume'), ('audio.m4s', 'audio.resume')) if (
            urlsplit(job.url).hostname in BILI) else (('ready.mp4', 'ready.resume'),)
        return sum(files.get(media, 0) for media, info in pairs if files.get(info))


def describe(w, key, data):
    try:
        job = _restore(w, key, data)
    except LookupError:
        return '下载 · ' + data['target'], '还没有匹配到这项下载的原链接。', False, False
    label = '下载 · ' + job.dest.name
    if os.path.lexists(job.dest):
        return label, '同名文件已存在。请在「我的资源」中核对，原件不会被覆盖。', False, False
    if any(j.url == job.url and j.state in ('等待', '下载中') for j in w.transfers):
        return label, '下载队列中已有相同任务。', False, False
    size = _parts(job)
    location = data['page'].split('/video/')[-1].replace('/?', ' · ').rstrip('/') if '/video/' in data['page'] else '已核对来源'
    quality = TIERS.get(job.quality, '可用最高') if data['page'] else '原画质'
    mode = ('下载后精学', '下载后听音轨', '仅下载')[job.mode]
    parts = (f'发现 {size:,} 字节片段，继续时重新核对服务器响应。校验不符可能重新下载。'
             if size else '没有可核对的断点，可重新下载。')
    return label, f'{location} · {quality} · {mode}。{parts}', bool(size), True


def resume(w, key, data, redo):
    if not w.available() or w.checking_account or not describe(w, key, data)[3 if redo else 2]:
        return False
    job = _restore(w, key, data)
    if job.mode != 2 and not w.allow_switch():
        return False
    if redo:
        # A fresh staging directory keeps the old partial files intact.
        job.stage = secrets.token_hex(12)
    if w.retired or w.account_page.frozen or store.records(w.study_home).get(key) != data:
        return False
    if job.mode != 2:
        w.auto.setChecked(False)
        w.reader.auto.setChecked(False)
    w.transfers[:] = [j for j in w.transfers if marker(j) != key or j.state == '完成']
    w.transfers.append(job)
    w.start_transfer(job)
    return w.transfer is job

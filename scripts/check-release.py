"""Check local Git history and the release snapshot without reading untracked files.

Scans raw Git bytes for common credential formats and project-specific private
paths. Does not unpack archives, fetch LFS objects, or inspect remote refs not
present locally. Markdown checks cover inline links and ATX headings used here.
Manually review remaining content, licenses, and any findings before publishing.
"""
import argparse
import os
import posixpath
import re
import subprocess
import sys
from urllib.parse import unquote, urlsplit


PRIVATE = re.compile(
    r'(^|/)(?:\.study-(?:location\.json|external|owner|(?:relocate|session)\.lock)|\.installation-id|(?:install|pending)-[\d.]+\.txt)$|'
    r'(^|/)(?:\.study-[^/]*\.tmp|lessons|\.updates|profiles365|下载视频|学习备份|中断任务备份|tasks465\.json|BiliLogin|screenshots?|截图|\.hoshi-part-[^/]*|\.recover461(?:\.json|-[^/]*))(?:/|$)'
    r'|(^|/)(?:account-service\.json|\.env(?:\..*)?|自定义词库\.tsv|offset32\.txt|secrets?\.json|id_rsa|id_ed25519'
    r'|(?:course35|context35|notebook35|timeline351|preferences353|appearance450|rolling460|edits|turbo10'
    r'|asr353|ocr353|ocr-[^/]*)\.json|[^/]*cookies?[^/]*)$'
    r'|\.(?:dpapi(?:\..*)?|sqlite3?|db)(?:-wal|-shm|-journal)?$'
    r'|\.(?:zip|7z|mp4|mkv|webm|m4s|mp3|m4a|wav|flac|srt|ass|vtt|log|resume|lnk|pem|p12|exe)$',
    re.I,
)
# Bound the patterns so a short overlap covers matches across read boundaries.
SENSITIVE = re.compile(
    rb'(?<![\w-])(?:sb_secret_|sb_publishable_|sbp_|whsec_|re_|sk-|gh[pousr]_|github_pat_|LTAI)[\w./+-]{16,128}'
    rb'|eyJ[\w-]{10,256}\.eyJ[\w-]{10,256}'
    rb'|-----BEGIN (?:RSA |EC |OPENSSH |ENCRYPTED )?PRIVATE KEY-----'
    rb'|(?i:bearer[ \t]{1,12}[\w.+/-]{20,128})'
    rb"""|(?i:\b(?:[\w]{0,64}_)?(?:api_?key|access_?token|refresh_?token|secret|password|sessdata)["']?"""
    rb"""[ \t]{0,12}[:=][ \t]{0,12}["']?[\w+/.-]{16,128}(?=[\s"',;}\]]|$))"""
    rb'|(?i:[a-z]:[\\/]{1,2}users[\\/]{1,2}|/(?:users|home)/)[^/\\\s]{1,128}[\\/]',
)
GIT_ENV = dict(os.environ, GIT_NO_LAZY_FETCH='1', GIT_NO_REPLACE_OBJECTS='1', GIT_TERMINAL_PROMPT='0')


def git(*args):
    return subprocess.check_output(['git', *args], stderr=subprocess.DEVNULL, env=GIT_ENV)


def tree(commit):
    data = git('ls-tree', '-rz', '--full-tree', commit) if commit else git('ls-files', '--stage', '--full-name', '-z')
    for entry in data.split(b'\0'):
        if not entry:
            continue
        metadata, path = entry.split(b'\t', 1)
        mode, kind, oid = metadata.split()
        if not commit:
            oid, stage = kind, oid
            if stage != b'0':
                raise ValueError('unmerged')
        if mode == b'160000':
            raise ValueError('unscanned submodule')
        yield path.decode('utf-8'), oid.decode('ascii')


def scan_objects(objects, markdown, findings):
    """Read each distinct blob or commit once, including deleted history."""
    documents = {}
    with subprocess.Popen(['git', 'cat-file', '--batch'], stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=GIT_ENV) as proc:
        for oid in sorted(objects):
            proc.stdin.write(oid.encode('ascii') + b'\n')
            proc.stdin.flush()
            _, _, length = proc.stdout.readline().split()
            remaining = int(length)
            tail = b''
            while remaining:
                data = proc.stdout.read(min(remaining, 1024 * 1024))
                if not data:
                    raise ValueError('truncated')
                remaining -= len(data)
                if SENSITIVE.search(tail + data):
                    findings.add(f'credential-or-local-path {oid[:12]}')
                tail = data[-1024:]
                if oid in markdown:
                    documents[oid] = documents.get(oid, b'') + data
            if proc.stdout.read(1) != b'\n':
                raise ValueError('invalid object')
        proc.stdin.close()
        if proc.wait():
            raise ValueError('batch failed')
    return documents


def markdown_links(snapshot, documents, findings):
    anchors = {}
    links = []
    for name, oid in snapshot.items():
        if not name.lower().endswith('.md'):
            continue
        seen = anchors[name] = set()
        fence = None
        for lineno, line in enumerate(documents.get(oid, b'').decode('utf-8-sig').splitlines(), 1):
            marker = re.match(r'^\s*(`{3,}|~{3,})', line)
            if marker and not fence:
                fence = marker.group(1)
            elif marker and marker.group(1).startswith(fence):
                fence = None
            elif not fence:
                heading = re.match(r'^#{1,6}\s+(.+)$', line)
                if heading:
                    slug = re.sub(r'[^\w -]', '', heading.group(1).strip().lower()).replace(' ', '-')
                    candidate, i = slug, 0
                    while candidate in seen:
                        i += 1
                        candidate = f'{slug}-{i}'
                    seen.add(candidate)
                for link in re.finditer(r'\]\(\s*([^\s)]+)', line):
                    url = urlsplit(link.group(1))
                    if not url.scheme and not url.netloc:
                        links.append((name, lineno, link.start(1) + 1, unquote(url.path), unquote(url.fragment)))
    for name, lineno, column, path, anchor in links:
        dest = posixpath.normpath(posixpath.join(posixpath.dirname(name), path)) if path else name
        if dest != '.' and dest not in snapshot and not any(p.startswith(dest + '/') for p in snapshot):
            problem = 'missing-link'
        elif anchor and dest in anchors and anchor not in anchors[dest]:
            problem = 'missing-heading'
        else:
            continue
        findings.add(f'{problem} {snapshot[name][:12]} line {lineno}:{column}')
    return len(links)


def check(index):
    if git('rev-parse', '--is-shallow-repository').strip() != b'false':
        raise ValueError('shallow')
    head = git('rev-parse', '--verify', 'HEAD').decode().strip()
    commits = git('rev-list', '--all', head).decode().splitlines()
    findings = set()
    blobs = set()
    snapshot = {}
    for commit in commits + ([None] if index else []):
        for name, oid in tree(commit):
            if name != 'assets/ja-zh.sqlite3' and PRIVATE.search(name):
                findings.add(f'private-path {(commit or "index")[:12]} blob {oid[:12]}')
            if SENSITIVE.search(name.encode()):
                findings.add(f'sensitive-name {(commit or "index")[:12]} blob {oid[:12]}')
            blobs.add(oid)
            if commit == (None if index else head):
                snapshot[name] = oid
    markdown = {oid for name, oid in snapshot.items() if name.lower().endswith('.md')}
    documents = scan_objects(blobs.union(commits), markdown, findings)
    links = markdown_links(snapshot, documents, findings)
    print(f'commits={len(commits)} blobs={len(blobs)} links={links} findings={len(findings)}')
    for finding in sorted(findings):
        print(finding)
    return int(bool(findings))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--index', action='store_true', help='check the staged snapshot instead of HEAD, plus history')
    try:
        sys.exit(check(parser.parse_args().index))
    except (OSError, ValueError, subprocess.SubprocessError):
        print('Incomplete check. Use a full local repository with readable objects and UTF-8 Markdown.', file=sys.stderr)
        sys.exit(2)

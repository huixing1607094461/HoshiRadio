"""Download a public recording into a private staging folder, then publish one MP4."""
from contextlib import contextmanager
from pathlib import Path
import base64
import heapq
import re
import shutil
from courses import read, write
from resume353 import stamp
import time
from urllib.parse import urlsplit,parse_qs,unquote
from urllib.request import Request,urlopen
from urllib.error import HTTPError, URLError
import av
from playwright.sync_api import Error as BrowserError
from bili_session import edge,login_flag
from recording import public_url,check
from media_title import bili_title, candidate, local_title

BILI=('www.bilibili.com','m.bilibili.com','bilibili.com','b23.tv')
CDNS=('.bilivideo.com','.bilivideo.cn','.akamaized.net','.bilibili.com')
CHUNK=4_000_000

def parse_link(text):
    m=re.search(r'https?://[^\s<>"【】]+',text,re.I)
    if not m:raise ValueError('请先在地址栏粘贴 B 站公开视频链接或 MP4 直链')
    url=m[0].rstrip("，。；、）】,;'")
    u=urlsplit(url)
    if not u.hostname or u.username is not None:raise ValueError('请使用不含登录信息的公开链接')
    if u.hostname in BILI:
        url=public_url(url)
        name=urlsplit(url).path.strip('/').split('/')[-1]
        page=parse_qs(urlsplit(url).query).get('p',['1'])[0]
        return url,name+('-P'+page if page!='1' else '')+'.mp4'
    if not u.path.lower().endswith('.mp4'):
        raise ValueError('暂支持 B 站公开视频页、b23.tv 短链及以 .mp4 结尾的视频直链')
    stem=unquote(u.path.split('/')[-1][:-4])
    stem=re.sub(r'[\\/:*?"<>|\x00-\x1f]','_',stem).strip('. ')[:80]
    if not stem or re.fullmatch(r'(con|nul|aux|prn|com\d|lpt\d)',stem,re.I):stem='视频'
    return url,stem+'.mp4'

def sources(track):
    links=[track.get('baseUrl') or track.get('base_url')]
    links+=track.get('backupUrl') or track.get('backup_url') or []
    return [url for url in links if url and url.startswith('https://')
            and (urlsplit(url).hostname or '').endswith(CDNS)]

# Use only actual player tracks, never advertised but unavailable tiers.
TIERS={6:'240P',16:'360P',32:'480P',64:'720P',74:'720P60',80:'1080P',
       112:'1080P 高码率',116:'1080P60',120:'4K',125:'HDR',126:'杜比视界',127:'8K'}
def qid(t):
    return int(t.get('id') or 0)

def quality_name(t):
    return TIERS.get(qid(t),str(t.get('height') or '?')+'P')

def rank_video(t):
    codec=t.get('codecs','').lower()
    return (int(t.get('width') or 0)*int(t.get('height') or 0),
            qid(t) in (116,74),qid(t)==112,codec.startswith('avc'),
            codec.startswith(('hev','hvc')),int(t.get('bandwidth') or 0))

def available_tracks(data):
    if data.get('is_preview') or data.get('isPreview') or data.get('drm_tech_type'):
        raise ValueError('预览或受限视频无法下载，请使用获准保存的本地文件')
    dash=data.get('dash') or {}
    video={}
    for t in sorted(dash.get('video') or [],key=rank_video,reverse=True):
        if sources(t) and qid(t) and not t.get('drm'):video.setdefault(qid(t),t)
    audio=[t for t in dash.get('audio') or [] if sources(t) and not t.get('drm')]
    if not video or not audio:raise ValueError('未找到可用的完整音视频轨道')
    return video,max(audio,key=lambda t:(t.get('codecs','').startswith('mp4a'),t.get('bandwidth') or 0))

def select_tracks(data,quality=0):
    options,audio=available_tracks(data)
    if quality and quality not in options:
        names='、'.join(quality_name(t) for t in options.values())
        raise ValueError('所选画质当前不可用，未降级下载。可选 '+names+'。请检查登录状态或重新读取画质')
    return options[quality] if quality else next(iter(options.values())),audio

def list_qualities(url,profile,stop,results):
    try:
        with public_media(url,stop,lambda *_:None,profile=profile) as (_,selected,_,_,options):
            choices=[(k,quality_name(t),str(t.get('width','?'))+' × '+str(t.get('height','?'))) for k,t in options.items()]
        results.put((choices,'',selected.get('_title','')))
    except ValueError as e:results.put(([],str(e)[:110],''))
    except Exception:results.put(([],'读取画质失败，请检查网络、播放权限和 Edge 后重试',''))


@contextmanager
def public_media(url,stop,emit,quality=0,profile=None):
    check(stop)
    emit('status','正在读取 B 站播放画质…')
    with edge(profile) as page:
        found=[]
        def watch(r):
            if 'playurl' not in r.url or not (urlsplit(r.url).hostname or '').endswith('.bilibili.com'):return
            try:
                data=r.json().get('data') or {}
                if data.get('dash'):found.append((parse_qs(urlsplit(r.url).query).get('cid',[''])[0],data))
            except (BrowserError,ValueError,AttributeError):pass
        page.on('response',watch)
        page.goto(public_url(url),wait_until='domcontentloaded',timeout=30000)
        check(stop)
        actual=public_url(page.url)
        if profile and login_flag(page) is not True:
            raise ValueError('未能确认登录状态，未降级下载。请点击登录按钮重新验证或登录')
        requested=parse_qs(urlsplit(url).query).get('p',[''])[0]
        part=int(parse_qs(urlsplit(actual).query).get('p',['1'])[0])
        if requested and int(requested)!=part:raise ValueError('分 P 与链接不一致，请在浏览器打开目标分 P 后重新复制地址')
        for _ in range(80):
            check(stop)
            # Edge may reload the player while its first playback request is pending.
            try:
                state=page.evaluate("""p=>{
                    const video=window.__INITIAL_STATE__?.videoData;
                    const target=video?.pages?.find(item=>item.page===p);
                    return {cid:target?.cid||(p===1?video?.cid:null),duration:target?.duration,
                            title:video?.title||document.querySelector('h1')?.innerText||
                                  document.querySelector('meta[property="og:title"]')?.content,
                            section:target?.part,multiple:video?.pages?.length>1,
                            play:window.__playinfo__?.data};
                }""",part)
            except BrowserError as exc:
                if 'Execution context was destroyed' not in str(exc):
                    raise
                check(stop)
                found.clear()
                page.wait_for_timeout(300)
                page.wait_for_load_state('domcontentloaded', timeout=15000)
                if profile and login_flag(page) is not True:
                    raise ValueError('页面重新加载后无法确认登录状态，请重新验证登录') from None
                continue
            if public_url(page.url) != actual:
                raise ValueError('页面跳转到了其他视频或分 P，请核对链接')
            cid=str(state.get('cid') or '')
            data=next((x for c,x in found if (c==cid and c) or (part==1 and not (c and cid))),None)
            if not data and part==1:data=state.get('play')
            if data and data.get('dash'):
                video,audio=select_tracks(data,quality)
                duration=(data.get('timelength') or 0)/1000 or data['dash'].get('duration',0)
                if duration and (state.get('duration') or 0)>duration+3:
                    raise ValueError('只能取得预览片段，未保存。请改选本地完整视频')
                options,_=available_tracks(data)
                title=bili_title(state,part)
                if title:video=dict(video,_title=title)
                yield page,video,audio,duration,options
                return
            page.wait_for_timeout(300)
        raise ValueError('未取得对应分 P 的音视频，请确认播放权限和链接')


# Some CDNs do not expose Content-Range to JS. Read the same response's header via Edge.
FETCH_RANGE="""async ([u,a,b])=>{
 const c=new AbortController(), timer=setTimeout(()=>c.abort(),20000);
 try {
  const r=await fetch(u,{headers:{Range:'bytes='+a+'-'+b},signal:c.signal});
  if(r.status!==206){await r.body?.cancel();return [r.status,'','']}
  const x=new Uint8Array(await r.arrayBuffer());
  let s=''; for(let i=0;i<x.length;i+=16384)s+=String.fromCharCode(...x.subarray(i,i+16384));
  return [r.status,r.headers.get('content-range'),btoa(s)]
 }finally{clearTimeout(timer)}
}"""
def read_range(page,url,start,end):
    ranges=[]
    def capture(r):
        if r.url==url and r.status==206 and r.request.resource_type=='fetch':
            ranges.append(r.headers.get('content-range'))
    page.on('response',capture)
    try:
        code,header,raw=page.evaluate(FETCH_RANGE,[url,start,end])
    finally:page.remove_listener('response',capture)
    hdr=header or next((h for h in reversed(ranges) if h),'')
    match=re.fullmatch(r'bytes (\d+)-(\d+)/(\d+)',hdr,re.I)
    if code!=206 or not match:raise ValueError('无法核对分段下载进度')
    first,last,total=map(int,match.groups())
    buf=base64.b64decode(raw,validate=True)
    if first!=start or last>end or last>=total or not buf or len(buf)!=last-first+1:
        raise ValueError('收到不完整的视频数据')
    return buf,total

def progress(emit, label, n, total):
    emit('download_progress', (label, n, total))


def track_chunk(page, track, stop, label, start, size, expected=0):
    urls = sources(track)
    for attempt in range(3):
        check(stop)
        try:
            buf, total = read_range(page, urls[attempt % len(urls)], start, start + size - 1)
            if expected and total != expected:
                raise ValueError('分段长度改变')
            check(stop)
            return buf, total
        except (BrowserError, ValueError):
            if attempt == 2:
                raise ValueError(label + '读取中断，请检查网络后重试') from None
            stop.wait(.6)


def transfer_tracks(page, video, audio, vpath, apath, stop, emit):
    # First requests are part of the actual file. Count both tracks against one total.
    vlabel = '视频轨 ' + quality_name(video)
    vfirst, vsize = track_chunk(page, video, stop, vlabel, 0, 128 * 1024)
    progress(emit, vlabel, len(vfirst), 0)
    afirst, asize = track_chunk(page, audio, stop, '音频轨', 0, 128 * 1024)
    total = vsize + asize
    if shutil.disk_usage(vpath.parent).free < total * 2:
        raise ValueError('本库下载目录空间不足，请腾出空间后重试')
    tracks = []
    for track, path, label, first, size in (
            (video, vpath, vlabel, vfirst, vsize),
            (audio, apath, '音频轨', afirst, asize)):
        meta = path.with_suffix('.resume')
        identity = stamp([qid(track), track.get('codecs'), size])
        n = path.stat().st_size if path.is_file() else 0
        reuse = False
        if len(first) <= n <= size and meta.is_file() and meta.read_bytes() == identity.encode('ascii'):
            with path.open('rb') as partial:
                reuse = partial.read(len(first)) == first
                if reuse and n > len(first):
                    at = max(0,n-16384)
                    partial.seek(at)
                    tail, _ = track_chunk(page,track,stop,label,at,n-at,size)
                    reuse = partial.read() == tail
        if not reuse:
            path.write_bytes(first)
            meta.write_text(identity,'ascii')
            n = len(first)
        tracks.append((track,path,label,n,size))
    received = sum(item[3] for item in tracks)
    progress(emit, '音视频', received, total)
    for track, path, label, n, size in tracks:
        with path.open('ab') as output:
            while n < size:
                buf, _ = track_chunk(page, track, stop, label, n, min(CHUNK, size - n), size)
                output.write(buf)
                n += len(buf)
                received += len(buf)
                progress(emit, label, received, total)


def remux(video,audio,dest,stop,title=''):
    def packets(container,src,target):
        for packet in container.demux(src):
            check(stop)
            if packet.dts is None:continue
            timestamp=packet.dts*packet.time_base
            packet.stream=target
            yield timestamp,packet
    with av.open(str(video)) as vf,av.open(str(audio)) as af,av.open(str(dest),'w',format='mp4') as out:
        if title:out.metadata['title']=title
        vs=vf.streams.video[0];aud=af.streams.audio[0]
        v=out.add_stream_from_template(vs);a=out.add_stream_from_template(aud)
        for _,packet in heapq.merge(packets(vf,vs,v),packets(af,aud,a),key=lambda item:item[0]):
            out.mux(packet)

def direct(url,path,stop,emit):
    """Use If-Range only with a strong ETag or server-provided HTTP modification date."""
    check(stop)
    meta = path.with_suffix('.resume')
    try:
        info = read(meta,{})
    except ValueError:
        info = {}
    n = path.stat().st_size if path.is_file() else 0
    marker = info.get('validator','')
    if (not isinstance(marker,str) or not marker or type(info.get('total'))!=int
            or not 0 < n < info['total']):
        n = 0
    headers = {'Accept':'video/mp4','Accept-Encoding':'identity'}
    if n:
        headers.update({'Range':f'bytes={n}-','If-Range':marker})
    try:
        response = urlopen(Request(url,headers=headers),timeout=20)
    except HTTPError as error:
        if not n or error.code != 416:
            raise
        error.close()
        meta.unlink(missing_ok=True)
        return direct(url,path,stop,emit)
    with response as r:
        if r.headers.get_content_type() in ('text/html','application/json'):
            raise ValueError('此链接没有返回 MP4 视频')
        etag = r.headers.get('ETag','')
        validator = etag if etag.startswith('"') else r.headers.get('Last-Modified','')
        length = int(r.headers.get('Content-Length') or 0)
        if r.status == 206 and n:
            m = re.fullmatch(r'bytes (\d+)-(\d+)/(\d+)',r.headers.get('Content-Range',''))
            if (not m or int(m[1])!=n or int(m[2])+1!=int(m[3]) or int(m[3])!=info['total']
                    or (length and length+n!=info['total']) or (validator and validator!=marker)):
                meta.unlink(missing_ok=True)
                raise ValueError('分段信息改变，请重试以重新下载')
            total = info['total']
        elif r.status == 200:
            n,total = 0,length
        else:
            raise ValueError('链接未返回可验证的完整视频')
        if shutil.disk_usage(path.parent).free<total-n:
            raise ValueError('磁盘空间不足')
        last = 0
        with path.open('ab' if n else 'wb') as f:
            if not n:
                write(meta,dict(validator=validator,total=total))
            progress(emit,'MP4',n,total)
            while True:
                check(stop)
                buf=r.read(256*1024)
                if not buf:break
                f.write(buf);n+=len(buf)
                if time.monotonic()-last>.25:
                    progress(emit,'MP4',n,total);last=time.monotonic()
        if total and n!=total:raise ValueError('视频传输不完整')
        progress(emit,'MP4',n,total)


def staging_id(url, quality, stage=''):
    data = [url, quality if urlsplit(url).hostname in BILI else 0]
    return stamp(data + ([stage] if stage else []))[:24]


@contextmanager
def staging(directory, url, quality, stop):
    key = staging_id(url, quality, getattr(stop, 'transfer_stage', ''))
    root = directory/('.hoshi-part-'+key)
    root.mkdir(exist_ok=True)
    names = ('video.m4s','audio.m4s','video.resume','audio.resume','ready.mp4','ready.resume')
    if root.resolve().parent != directory.resolve() or root.is_symlink() or root.is_junction():
        raise ValueError('下载暂存目录不安全')
    for name in names:
        path = root/name
        if path.is_symlink() or (path.exists() and (not path.is_file() or path.stat().st_nlink != 1)):
            raise ValueError('下载暂存文件异常')
    clear = False
    try:
        yield root
        clear = True
    finally:
        if clear or (stop.is_set() and not getattr(stop,'keep',False)):
            for name in names:
                try:(root/name).unlink(missing_ok=True)
                except OSError:pass
            try:root.rmdir()
            except OSError:pass


def validate(path,expected=0):
    with path.open('rb') as f:
        if f.read(8)[4:]!=b'ftyp':raise ValueError('文件并非标准 MP4，请检查视频地址')
    with av.open(str(path),format='mp4') as f:
        if not f.streams.video or not f.streams.audio:raise ValueError('视频缺少音轨或画面')
        for stream in (f.streams.video[0],f.streams.audio[0]):
            duration=float(stream.duration*stream.time_base) if stream.duration else (f.duration or 0)/1e6
            if duration<=0 or (expected and abs(duration-expected)>max(3,expected*.005)):
                raise ValueError('音视频时长与节目不一致，未保存')
    for stream in ('video','audio'):
        with av.open(str(path),format='mp4') as f:
            if next(f.decode(**{stream:0}),None) is None:raise ValueError('无法解码音视频，请检查文件')

def download(url,dest,stop,emit,quality=0,profile=None,auto_name=False):
    url,_=parse_link(url)
    dest=Path(dest)
    if dest.suffix.lower()!='.mp4':raise ValueError('请选择 .mp4 文件名')
    if dest.exists():raise FileExistsError()
    dest.parent.mkdir(parents=True,exist_ok=True)
    expected=0
    with staging(dest.parent,url,quality,stop) as root:
        final=root/'ready.mp4'
        check(stop)
        if urlsplit(url).hostname in BILI:
            with public_media(url,stop,emit,quality,profile) as (page,video,audio,expected,_):
                v=root/'video.m4s';a=root/'audio.m4s'
                transfer_tracks(page,video,audio,v,a,stop,emit)
            emit('download_stage','正在合并音视频轨道…')
            title=video.get('_title','')
            try:
                remux(v,a,final,stop,title)
            except (av.error.FFmpegError, ValueError, IndexError):
                for marker in ('video.resume','audio.resume'):
                    (root/marker).unlink(missing_ok=True)
                raise
        else:
            direct(url,final,stop,emit)
            title=local_title(final) if auto_name else ''
        if auto_name and title:
            dest=candidate(dest.parent,title)
        check(stop);emit('download_stage','正在检查 MP4 的画面和音轨…')
        try:
            validate(final,expected)
        except (av.error.FFmpegError, ValueError, IndexError):
            for marker in ('video.resume','audio.resume','ready.resume'):
                (root/marker).unlink(missing_ok=True)
            raise
        if urlsplit(url).hostname in BILI:
            with av.open(str(final)) as media:
                actual=media.streams.video[0]
                if any(video.get(k) and int(video[k])!=getattr(actual,k) for k in ('width','height')):
                    raise ValueError('合并后的分辨率与所选轨道不符，未保存')
        check(stop)
        if dest.exists():raise FileExistsError()
        final.rename(dest) # Within one directory, Windows refuses to replace an existing file.
    return dest

def worker(url,dest,stop,emit,quality=0,profile=None,auto_name=False):
    try:
        from appearance450 import _directory
        with _directory(Path(dest).parent):
            path=download(url,dest,stop,emit,quality,profile,auto_name)
    except InterruptedError:msg='下载已取消'
    except FileExistsError:msg='目标文件已存在，请使用已有文件或另选文件名'
    except BrowserError:msg='无法读取公开页面或媒体，请检查 Edge、网络和播放权限'
    except (ValueError,IndexError) as e:msg=str(e)[:120]
    except URLError:msg='网络请求失败，请确认链接仍有效且可以直接下载'
    except av.error.FFmpegError:msg='媒体合并或解码失败，请检查链接是否返回完整视频'
    except OSError as e:msg='保存失败，请检查磁盘空间和目录权限 · '+str(e.errno)
    except Exception:msg='下载未完成，请检查链接和网络后再试'
    else:
        emit('saved',path);return
    emit('download_error','下载已取消' if stop.is_set() else msg)


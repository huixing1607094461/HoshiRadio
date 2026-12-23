"""Public Bilibili recordings via a temporary, signed-out Edge session."""
from pathlib import Path
import os,re,time,base64,urllib.parse,threading,sys,json,hashlib
from playwright.sync_api import sync_playwright
from faster_whisper import WhisperModel
from media_title import local_title, online_audio_title, reference, platform_title
import numpy as np
import av,wave
HOME=Path(sys.executable).parent if getattr(sys,'frozen',False) else Path(__file__).resolve().parents[1]
os.environ['PATH']=str(HOME/'gpu')+os.pathsep+os.environ['PATH']
def check(stop):
    if stop.is_set():raise InterruptedError()
def public_url(s):
    u=urllib.parse.urlsplit(s)
    if u.scheme not in ('https','http') or u.hostname not in ('www.bilibili.com','bilibili.com','m.bilibili.com','b23.tv') or u.username:raise ValueError('请使用 B 站公开录播链接或本地文件')
    if u.hostname=='b23.tv' and re.fullmatch(r'/[\w-]+/?',u.path):return 'https://b23.tv'+u.path
    m=re.match(r'/video/(BV[0-9A-Za-z]{10}|av[0-9]+)(?:/|$)',u.path)
    if not m:raise ValueError('请输入视频页链接，例如 https://www.bilibili.com/video/BV…')
    p=urllib.parse.parse_qs(u.query).get('p',['1'])[0]
    return 'https://www.bilibili.com/video/'+m[1]+'/'+('?p='+p if p.isdigit() and int(p)>1 else '')
FETCH="""async ([url,start])=>{
const ctrl=new AbortController(),timer=setTimeout(()=>ctrl.abort(),45000);
try{
const r=await fetch(url,{headers:{Range:'bytes='+start+'-'+(start+3999999)},signal:ctrl.signal});
if(r.status!==206)throw Error('audio '+r.status);
const size=Number((r.headers.get('content-range')||'').split('/')[1])||0;
const x=new Uint8Array(await r.arrayBuffer());let a='';
for(let i=0;i<x.length;i+=16384)a+=String.fromCharCode(...x.subarray(i,i+16384));
return [size,btoa(a)]}finally{clearTimeout(timer)}
}"""
def fetch(url,path,stop,emit,limit=0):
    emit('status','正在用独立 Edge 会话读取公开音轨…')
    with sync_playwright() as pw:
        b=pw.chromium.launch(channel='msedge',headless=True,args=['--mute-audio','--autoplay-policy=no-user-gesture-required'])
        try:
            page=b.new_page()
            audio=[]
            def on_response(r):
                if 'playurl' in r.url:
                    try:
                        choices=r.json()['data']['dash']['audio']
                        audio.append(max(choices,key=lambda x:x['bandwidth'])['baseUrl'])
                    except Exception:pass
                elif r.status==206 and re.search(r'-302\d+.*m4s',r.url):audio.append(r.url)
            page.on('response',on_response)
            page.goto(public_url(url),wait_until='domcontentloaded',timeout=60000)
            for _ in range(90):
                check(stop);page.wait_for_timeout(500)
                if audio:break
            if not audio:raise ValueError('未取得公开音轨，请确认视频可免登录播放，或选本地文件')
            src=audio[0]
            title=online_audio_title(page)
            if title:emit('import_title',title)
            if urllib.parse.urlsplit(page.url).hostname not in ('www.bilibili.com','m.bilibili.com'):raise ValueError('未知视频页面')
            if not (src.startswith('https://') and (urllib.parse.urlsplit(src).hostname or '').endswith(('.bilivideo.com','.bilivideo.cn','.akamaized.net','.bilibili.com'))):raise ValueError('无法确认音轨来源')
            size=0
            with path.open('wb') as f:
                while True:
                    check(stop)
                    for attempt in range(3):
                        try:
                            total,data=page.evaluate(FETCH,[src,size]);break
                        except Exception:
                            if attempt==2:raise ValueError('音轨读取中断，请重试或选择本地视频')
                            page.wait_for_timeout(900)
                    buf=base64.b64decode(data)
                    if not buf:raise ValueError('空音轨')
                    f.write(buf);size+=len(buf)
                    emit('status',f'音轨已读取 {size/1e6:.1f} MB')
                    if (limit and size>=limit) or (total and size>=total) or len(buf)<4000000:break
                    if size>1500000000:raise ValueError('超长节目请使用本地文件')
        finally:b.close()
def decode(path,out,stop,limit=0):
    with av.open(str(path)) as f,wave.open(str(out),'wb') as w:
        if not f.streams.audio:raise ValueError('没有音轨')
        w.setparams((1,2,16000,0,'NONE',''))
        res=av.AudioResampler(format='s16',layout='mono',rate=16000)
        for frame in f.decode(audio=0):
            check(stop)
            for a in res.resample(frame):w.writeframesraw(a.to_ndarray().tobytes())
            if limit and w.tell()>=limit*16000:return
        for a in res.resample(None):w.writeframesraw(a.to_ndarray().tobytes())
        if w.tell()<1600:raise ValueError('音频过短')
def analyze(wav,stop,emit,device):
    emit('status','加载 Large-v3-Turbo  ·  '+device.upper())
    model=WhisperModel(str(HOME/'model'),device=device,compute_type='float16' if device=='cuda' else 'int8',cpu_threads=8)
    result=[]
    with wave.open(str(wav),'rb') as w:
        duration=w.getnframes()/16000
        while w.tell()<w.getnframes():
            check(stop)
            offset=w.tell()/16000
            a=np.frombuffer(w.readframes(16000*180),dtype='<i2').astype('float32')/32768
            if len(a)<1600:break
            segs,_=model.transcribe(a,language='ja',beam_size=5,temperature=[0,0.2,0.4],no_repeat_ngram_size=8,repetition_penalty=1.05,condition_on_previous_text=False,vad_filter=True,vad_parameters=dict(max_speech_duration_s=12,min_silence_duration_ms=350,speech_pad_ms=300),word_timestamps=False,chunk_length=10)
            for s in segs:
                check(stop)
                txt=s.text.strip()
                if not txt:continue
                start=round(offset+s.start,2);end=round(offset+s.end,2)
                uncertain=bool(s.avg_logprob<-.8 or end-start>9 or end-start<.15 or re.search(r'(.{2,12})\1\1',txt) or (result and result[-1][2]==txt) or re.search('さゆか|サユカ|サヨカ',txt))
                result.append([start,end,txt,uncertain])
                emit('status',f'{device.upper()}  ·  已分析 {min(100,int(end/duration*100))}%   /   {len(result)} 段')
    return result
def prepare(source,stop,emit,device='cuda',force=False,limit=0,vocals=False,seed=None):
    isweb=source.startswith(('https://','http://'))
    if isweb:key=public_url(source)
    else:
        p=Path(source).resolve()
        key=str(p)+str(p.stat().st_mtime_ns)+str(p.stat().st_size)
    folder=HOME/'lessons'/hashlib.sha256((key+str(limit)+('v3voc' if vocals else 'v2')).encode()).hexdigest()[:20]
    folder.mkdir(parents=True,exist_ok=True)
    wav=folder/'audio.wav';db=folder/'turbo10.json'
    media=folder/'stream.m4s'
    temp=folder/'new.wav'
    if not wav.exists() or force:
        try:
            if isweb:fetch(source,media,stop,emit,4000000 if limit else 0)
            emit('status','正在提取单声道原音…')
            if vocals:
                from study import separate
                separate(media if isweb else source,temp,stop,emit)
            else:decode(media if isweb else source,temp,stop,limit)
            check(stop);temp.replace(wav)
        finally:
            media.unlink(missing_ok=True);temp.unlink(missing_ok=True)
    if db.exists() and not force:return wav,json.loads(db.read_text(encoding='utf8')),'本地缓存'
    if seed:
        from courses import write
        check(stop)
        lines=[r[:4] for r in seed]
        write(db, lines)
        return wav,lines,'外挂字幕'
    try:lines=analyze(wav,stop,emit,device)
    except (RuntimeError,ValueError) as e:
        if device!='cuda':raise
        check(stop);emit('status','显卡不可用，转用 CPU')
        lines=analyze(wav,stop,emit,'cpu');device='CPU 回退'
    check(stop)
    if not lines:raise ValueError('没有识别到日语对白')
    tmp=folder/'new.json';tmp.write_text(json.dumps(lines,ensure_ascii=False),encoding='utf8');tmp.replace(db)
    return wav,lines,device.upper()
def run(source,stop,emit,device,force,vocals=False,top=None,audio_only=False,precise=False,sidecar=None):
    try:
        from courses import timeline, write, content, read
        from captions351 import attach, original, revision
        seed = sidecar if sidecar and sidecar[0][2] else None
        wav,lines,mode=prepare(source,stop,emit,device,force and sidecar is None,vocals=vocals,seed=seed)
        seeded=mode=='外挂字幕'
        data=timeline(wav.parent)
        hints=['']*len(lines)
        local=not source.startswith(('https://','http://'))
        if vocals:mode+=' · 人声'
        if audio_only:mode+=' · 仅音频'
        if local:
            name=local_title(source)
            ref=reference(Path(source).stem)
            if not name and ref:
                try:
                    old=json.loads(wav.with_name('course35.json').read_text(encoding='utf8'))
                    if old.get('renamed') or old.get('from_platform'):
                        ref=None
                except (OSError,ValueError,AttributeError):
                    pass
            if not name and ref:
                emit('status','正在读取原平台视频标题…')
                name=platform_title(ref)
            if name:emit('import_title',name)
        if sidecar:
            if seeded and not data:
                rows=original(lines, [r[4] for r in sidecar])
                data=dict(rows=rows, original=rows, undo=[])
            else:
                rows=content(dict(read(wav.with_name('course35.json'),{}),folder=wav.parent), with_keys=True)
                data=revision(data, rows, 'import', attach(rows,sidecar))
            check(stop)
            if data:
                write(wav.with_name('timeline351.json'), data)
            mode+=' · 字幕已载入'
        elif data and not force:
            mode+=' · 已编辑字幕'
        elif top is not None and local and not audio_only:
            from study import subtitles
            prefix='precise-' if precise else ''
            cache=wav.with_name(f'ocr-{prefix}{top}.json')
            try:
                if cache.exists() and not force:hints=json.loads(cache.read_text('utf8'))
                if force or not cache.exists() or len(hints)!=len(lines):
                    hints=subtitles(source,lines,stop,emit,top,precise)
                    write(cache,hints)
                mode+=f' · OCR {sum(bool(x) for x in hints)} 段'
            except InterruptedError:raise
            except Exception as e:mode+=' · OCR 失败 '+str(e)[:70]
        check(stop)
        if force and not sidecar and data:
            rows=original(lines,hints)
            write(wav.with_name('timeline351.json'), revision(data, data['rows'], 'analyze', rows))
        emit('lesson',(wav,lines,mode,source if local and not audio_only else '',hints,vocals,source if local else ''))
    except InterruptedError:emit('status','已停止')
    except Exception as e:emit('status','导入失败  '+str(e).splitlines()[0].split('?')[0][:140])
    finally:emit('done',None)

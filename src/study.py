import numpy as np,cv2,onnxruntime as ort,soxr,av,wave,threading,json,os,sys,re
from pathlib import Path
ROOT=Path(sys.executable).parent if getattr(sys,'frozen',False) else Path(__file__).resolve().parents[1]
ASSETS=ROOT/'assets'
def session(name):
    cfg=ort.SessionOptions();cfg.intra_op_num_threads=min(6,os.cpu_count() or 2)
    cfg.inter_op_num_threads=1
    return ort.InferenceSession(str(ASSETS/name),sess_options=cfg,providers=['CPUExecutionProvider'])
def infer(net,x):
    return net.run(None,{net.get_inputs()[0].name:np.ascontiguousarray(x,dtype=np.float32)})[0]
def check(stop):
    if hasattr(stop,'gate'):stop.gate()
    if stop.is_set():raise InterruptedError()
def separate(src,out,stop,emit):
    emit('status','加载 Kim Vocal 2 · 本地人声分离')
    net=session('Kim_Vocal_2.onnx')
    fft,hop=7680,1024
    n=255*hop;edge=22050;stride=n-edge*2
    win=np.hanning(fft+1)[:-1].astype('float32')
    def isolate(sound):
        z=np.pad(sound,((0,0),(fft//2,fft//2)),mode='reflect')
        z=np.lib.stride_tricks.sliding_window_view(z,fft,axis=1)[:,::hop]
        f=np.fft.rfft(z*win,axis=-1)[:,:,:3072].transpose(0,2,1)
        pred=infer(net,np.stack([f.real,f.imag],axis=1).reshape(1,4,3072,256))[0]
        y=np.fft.irfft((pred[::2]+1j*pred[1::2]).transpose(0,2,1),n=fft,axis=-1)*win
        buf=np.zeros((2,n+fft),np.float32);den=np.zeros(n+fft,np.float32)
        for i in range(256):
            sl=slice(i*hop,i*hop+fft)
            buf[:,sl]+=y[:,i];den[sl]+=win**2
        sl=slice(fft//2+edge,fft//2+n-edge)
        return (buf[:,sl]/den[sl]).mean(0)*1.009
    with av.open(str(src)) as container,wave.open(str(out),'wb') as w:
        w.setparams((1,2,16000,0,'NONE',''))
        rate=soxr.ResampleStream(44100,16000,1,dtype='float32')
        res=av.AudioResampler(format='fltp',layout='stereo',rate=44100)
        buf=np.zeros((2,edge),np.float32);done=0
        def frames():
            for f in container.decode(audio=0):
                yield from res.resample(f)
            yield from res.resample(None)
        def process(x,last=False):
            nonlocal done
            check(stop)
            count=min(stride,x.shape[1]-edge)
            snd=isolate(np.pad(x[:,:n],((0,0),(0,max(0,n-x.shape[1]))))[:,:n])[:count]
            done+=count
            pcm=rate.resample_chunk(snd,last=last)
            w.writeframesraw((pcm.clip(-1,1)*32767).astype('<i2').tobytes())
            emit('analysis_progress',('分离人声',done,int((container.duration or 0)*44100/1e6),0))
            emit('status',f'正在分离人声 · 已处理 {done/44100:.0f} 秒 / {int((container.duration or 0)/1e6)} 秒')
        block=[];size=0
        for f in frames():
            check(stop)
            block.append(f.to_ndarray());size+=f.samples
            if size+buf.shape[1]>=n:
                buf=np.concatenate([buf]+block,axis=1);block=[];size=0
                while buf.shape[1]>=n:process(buf);buf=buf[:,stride:]
        buf=np.concatenate([buf]+block,axis=1)
        while buf.shape[1]>edge:
            process(buf,buf.shape[1]<=stride+edge);buf=buf[:,stride:]
        if not w.tell():raise ValueError('未找到人声轨道')
class Reader:
    def __init__(self):
        self.det=session('ch_PP-OCRv4_det_infer.onnx');self.rec=session('ch_PP-OCRv4_rec_infer.onnx')
        self.keys=['']+self.rec.get_modelmeta().custom_metadata_map['character'].splitlines()+[' ']
    def read(self,img):
        h,w=img.shape[:2]
        if h<10 or w<32:return []
        scale=min(1.6,1100/w);W=max(32,round(w*scale/32)*32);H=max(32,round(h*scale/32)*32)
        x=cv2.resize(img,(W,H)).astype('float32')/255
        x=(x-[.485,.456,.406])/[.229,.224,.225]
        pred=infer(self.det,x.transpose(2,0,1)[None])[0,0]
        contours,_=cv2.findContours((pred>.32).astype('uint8'),cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)
        rows=[]
        for cnt in sorted(contours,key=cv2.contourArea,reverse=True)[:14]:
            l,t,b,d=cv2.boundingRect(cnt)
            if b<10 or d<4 or b<d*.8:continue
            a=int(max(0,l-.65*d)*w/W);y=int(max(0,t-.48*d)*h/H)
            crop=img[y:int((t+1.5*d)*h/H),a:int((l+b+.65*d)*w/W)]
            width=max(24,min(1200,round(48*crop.shape[1]/crop.shape[0])))
            z=cv2.resize(crop,(width,48)).astype('float32')/127.5-1
            z=np.pad(z,((0,0),(0,max(0,320-width)),(0,0)))
            p=infer(self.rec,z.transpose(2,0,1)[None])[0];prev=0;text='';conf=[]
            for idx,score in zip(p.argmax(1),p.max(1)):
                if idx and idx!=prev and idx<len(self.keys):
                    text+=self.keys[idx];conf.append(score)
                prev=idx
            text=text.strip()
            if conf and np.mean(conf)>.57 and re.search('[一-龥]',text) and not re.search('[ぁ-ゟァ-ヿ]|登录|试看|高清视|免享|哔哩',text):
                rows.append((y,a,text))
        return [r[2] for r in sorted(rows)]
def consensus(samples):
    # Count once per frame. Use the central frame to break ties.
    from collections import Counter
    values = [' / '.join(dict.fromkeys(parts))[:200] for parts in samples]
    votes = Counter(norm(s) for s in values if s)
    return max((s for s in values if s), key=lambda s: votes[norm(s)], default='')


def frames(container, start, stop):
    origin = (container.start_time or 0)/1e6
    if start > 2:
        try:
            container.seek(int((origin+start-.5)*1e6))
        except av.error.FFmpegError:
            pass
    for frame in container.decode(video=0):
        check(stop)
        if frame.time is not None:
            yield frame.time-origin, frame


def subtitles(src,lines,stop,emit,top,precise=False,region=None,reader=None):
    check(stop)
    if reader is None:
        emit('status','加载本地中文字幕识别模型…')
        reader=Reader()
    fractions=(.5,.24,.76) if precise else (.52,)
    samples=[[[] for _ in fractions] for _ in lines]
    times=sorted((a+(b-a)*ratio if precise else a+min((b-a)*ratio,3.5),i,k)
                 for i,(a,b,*_) in enumerate(lines) for k,ratio in enumerate(fractions))
    with av.open(str(src)) as c:
        if not c.streams.video or not times:
            raise ValueError('此文件没有视频画面')
        st=c.streams.video[0]
        st.thread_type='AUTO'
        left,upper,right,lower=region or (0,top,1,1)
        j=0
        for t,f in frames(c,times[0][0],stop):
            if t<times[j][0]:
                continue
            img=f.to_ndarray(format='bgr24')
            parts=reader.read(img[int(f.height*upper):int(f.height*lower),
                                  int(f.width*left):int(f.width*right)])
            while j<len(times) and times[j][0]<=t:
                _,i,k=times[j]
                samples[i][k]=parts
                j+=1
            emit('status',f'中文字幕 OCR · {j} / {len(times)}')
            if j==len(times):
                break
    return [consensus(parts) for parts in samples]


def norm(s):
    return re.sub(r'[\s·・!！,，。]+','',s).casefold().translate({i:i-96 for i in range(0x30a1,0x30f7)})
class Terms:
    def __init__(self, home=None):
        self.rows=json.loads((ASSETS/'terms.json').read_text('utf8'))
        vocab=(home or ROOT)/'自定义词库.tsv'
        for l in vocab.read_text('utf-8-sig').splitlines() if vocab.exists() else []:
            if l and not l.startswith('#') and l.count('\t')>=2:
                a,b,c=l.split('\t',2);self.rows.insert(0,['自定义','用户',a,b,c])
        self.index=[]
        for row in self.rows:
            tokens={norm(s) for s in (row[2]+'|'+row[3]+'|'+row[4]).split('|') if len(norm(s))>=2}
            self.index.append((row,tokens))
    def match(self,ja,zh,group):
        a,b=norm(ja),norm(zh);found=[]
        for row,keys in self.index:
            if group!='全部' and row[0] not in (group,'通用','自定义'):continue
            n=max((len(k) for k in keys if k in a or k in b),default=0)
            if n and not (row[1]=='歌曲' and n<3):found.append((n,row))
        return [r for _,r in sorted(found,key=lambda x:-x[0])[:5]]


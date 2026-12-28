"""Prepare only the enumerated runtime resources. Never copy user content."""
import argparse, hashlib, json, shutil, tempfile, urllib.request, zipfile
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
FILES=json.loads((ROOT/'scripts/models.json').read_text())
def valid(path,key):
    if not path.is_file():return False
    with path.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()==FILES[key]

def fetch(key,folder):
    name=Path(key).name
    target=folder/name
    if key.startswith('model/'):
        url='https://huggingface.co/mobiuslabsgmbh/faster-whisper-large-v3-turbo/resolve/main/'+name
    elif name=='Kim_Vocal_2.onnx':
        url='https://huggingface.co/aaatmy/uvr-mdx-net-onnx/resolve/main/'+name
    else:
        wheel=folder/'rapidocr.whl'
        if not wheel.exists():
            with urllib.request.urlopen('https://pypi.org/pypi/rapidocr-onnxruntime/1.4.4/json',timeout=60) as r:
                record=next(i for i in json.load(r)['urls'] if i['filename'].endswith('.whl'))
            urllib.request.urlretrieve(record['url'],wheel)
            if hashlib.sha256(wheel.read_bytes()).hexdigest()!=record['digests']['sha256']:raise ValueError('wheel mismatch')
        with zipfile.ZipFile(wheel) as archive:
            with archive.open(next(x for x in archive.namelist() if x.endswith('/'+name))) as src,target.open('wb') as dst:
                shutil.copyfileobj(src,dst)
        return target
    urllib.request.urlretrieve(url,target)
    return target

def main():
    args=argparse.ArgumentParser()
    mode=args.add_mutually_exclusive_group(required=True)
    mode.add_argument('--from-dir',type=Path)
    mode.add_argument('--download',action='store_true')
    mode.add_argument('--check',action='store_true')
    args.add_argument('--out',type=Path,default=ROOT)
    args.add_argument('--cpu',action='store_true',help='skip optional GPU libraries')
    opt=args.parse_args()
    out=opt.out.resolve()
    out.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        for key in FILES:
            dest=out/key
            if not valid(dest,key):
                if opt.check or dest.exists():raise SystemExit('Missing or mismatched resource: '+key)
                src=opt.from_dir/key if opt.from_dir else fetch(key,Path(tmp))
                if not valid(src,key):raise SystemExit('Check resource version: '+key)
                dest.parent.mkdir(exist_ok=True)
                shutil.copy2(src,dest)
            print('OK',key)
    if opt.check:return
    if not opt.cpu and opt.from_dir:
        for p in (opt.from_dir/'gpu').glob('*.dll'):
            (out/'gpu').mkdir(exist_ok=True)
            if not (out/'gpu'/p.name).exists():shutil.copy2(p,out/'gpu'/p.name)
    if out!=ROOT:
        for path in ('LICENSE','assets/terms.json','assets/日中词典.txt','assets/ja-zh.sqlite3','assets/LICENSE-DATA','src/RoseSI-LICENSE.txt'):
            dst=out/path
            dst.parent.mkdir(exist_ok=True)
            shutil.copy2(ROOT/path,dst)
        shutil.copytree(ROOT/'notices',out/'notices',dirs_exist_ok=True)
    if not (out/'自定义词库.tsv').exists():shutil.copy2(ROOT/'词库模板.tsv',out/'自定义词库.tsv')

if __name__=='__main__':main()

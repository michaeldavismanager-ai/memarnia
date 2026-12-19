"""Build a bounded static feed from separate, writable working state."""
import os,sys,json,shutil,sqlite3,hashlib,subprocess,time
from pathlib import Path
from contextlib import closing
ROOT=Path(__file__).resolve().parent
STATE=ROOT/'state'
SITE=ROOT/'public'
MAX_BYTES=400*1024*1024

def initialize():
    STATE.mkdir(exist_ok=True)
    if not (STATE/'feed.db').is_file():
        shutil.copytree(ROOT/'seed',STATE,dirs_exist_ok=True)
    os.chdir(STATE)

def collect(only_youtube=False):
    # Finish cleanly even if a single provider fails.
    import app
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(3) as pool:
        tasks=[pool.submit(app.job,name,fn) for name,fn in app.jobs().items() if not only_youtube or name=='youtube']
        for task in tasks:task.result()
    for name,status in app.state.items():
        print(name,json.dumps(status))
        if status['status']=='failed' or str(status['status']).startswith('http_'):
            print('::warning::'+name+' unavailable. Keeping cached items.')

def publish():
    import app
    SITE.mkdir(exist_ok=True)
    shutil.copytree(ROOT/'static',SITE/'static',dirs_exist_ok=True)
    shutil.move(SITE/'static/index.html',SITE/'index.html')
    media=SITE/'media'
    media.mkdir(exist_ok=True)
    keep=set()
    posts=[]
    total=0
    with closing(sqlite3.connect('feed.db')) as db:
        db.row_factory=sqlite3.Row
        for row in db.execute("SELECT id,url,source,published,caption,reactions as score,w,h,duration FROM posts WHERE hidden=0 AND (duration IS NOT NULL OR source='youtube') ORDER BY published DESC,url DESC"):
            names=[row['id']+'.webp']
            if row['duration']:names.append(row['id']+'.mp4')
            files=[STATE/'media'/name for name in names]
            if not all(f.is_file() and f.stat().st_size for f in files):continue
            size=sum(f.stat().st_size for f in files)
            if total+size>MAX_BYTES or len(posts)>=1000:continue
            total+=size
            for f in files:
                shutil.copyfile(f,media/f.name)
                keep.add(f.name)
            posts.append(dict(row))
        if not posts:raise RuntimeError('No valid posts. Refusing empty deployment.')
        for f in media.iterdir():
            if f.is_file() and f.name not in keep:f.unlink()
        for f in (STATE/'media').iterdir():
            if f.is_file() and f.suffix in ('.webp','.mp4') and f.name not in keep:f.unlink()
    data={'posts':posts,'sources':{**app.social.NAMES,**app.sources}}
    (SITE/'feed.json').write_text(json.dumps(data,ensure_ascii=False),encoding='utf8')
    clips=[p for p in posts if p['source']=='youtube']
    if 'youtube' in app.state:
        status=app.state['youtube']
        report=['## YouTube Shorts', '', 'Результат збору `'+json.dumps(status,ensure_ascii=False)+'`', '', 'Роликів у зібраній стрічці — '+str(len(clips))]
        if not clips:
            print('::warning::No real YouTube Shorts in this build. See the job summary.')
        for clip in clips[:5]:
            if clip['duration'] is None:
                report.append('- '+clip['url']+' — плеєр YouTube, без локального MP4')
                continue
            video=media/(clip['id']+'.mp4')
            subprocess.run(['ffmpeg','-nostdin','-loglevel','error','-xerror','-i',str(video),'-t','2','-f','null','-'],check=True,timeout=30)
            report.append('- '+clip['url']+' ('+str(clip['duration'])+' с) — декодування перевірено')
        if os.getenv('GITHUB_STEP_SUMMARY'):
            with open(os.environ['GITHUB_STEP_SUMMARY'],'a') as f:print('\n'.join(report),file=f)
    h=hashlib.sha256()
    for f in sorted(SITE.rglob('*')):
        if f.is_file():
            h.update(str(f.relative_to(SITE)).encode())
            h.update(hashlib.file_digest(f.open('rb'),'sha256').digest())
    digest=h.hexdigest()
    old=STATE/'published.sha256'
    changed=not old.exists() or old.read_text()!=digest
    old.write_text(digest)
    print(f'{len(posts)} posts, {total//1024**2} MiB of media')
    if 'GITHUB_OUTPUT' in os.environ:
        with open(os.environ['GITHUB_OUTPUT'],'a') as out:print('changed='+str(changed).lower(),file=out)

if __name__=='__main__':
    initialize()
    if '--youtube' in sys.argv:collect(True)
    elif '--refresh' in sys.argv:collect()
    publish()

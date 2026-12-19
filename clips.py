"""Local, bounded ingestion of public clips. No user login or paid API."""
import json,os,re,subprocess,sys,tempfile,shutil
from pathlib import Path
from contextlib import closing
import hashlib, logging, threading
ENCODER=threading.Semaphore(1)

LIMIT=36*1024*1024
ROOT=Path('media')
def run(args,timeout=90):
    return subprocess.run(args,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,check=True,timeout=timeout).stdout

def extract(url,dest=None):
    args=[sys.executable,'-m','yt_dlp','--ignore-config','--js-runtimes','node','--no-cache-dir','--compat-options','no-certifi','--no-warnings','--socket-timeout','12','--retries','0','--extractor-retries','0']
    if dest is None:
        return json.loads(run(args+['--flat-playlist','--playlist-end','8','-J',url],65))['entries']
    formats='best[ext=mp4][height<=1280]/best[ext=mp4]'
    if url.startswith('https://www.youtube.com/shorts/'):
        formats='bv[ext=mp4][height<=1280]+ba[ext=m4a]/'+formats
    result=subprocess.run(args+['--no-playlist','--max-filesize',str(LIMIT),'--no-progress',
        '--match-filters','duration <=? 180','--merge-output-format','mp4','-f',formats,
        '-o',str(dest),url],capture_output=True,timeout=110)
    if result.returncode or not dest.is_file():
        error=result.stderr.decode('utf8','replace').lower()
        # Avoid exposing signed URLs, request parameters or third-party output.
        categories=[('not a bot','verification required'),('sign in','login required'),
                    ('http error 403','HTTP 403'),('http error 429','rate limited'),
                    ('requested format','no suitable format'),('video unavailable','unavailable'),
                    ('file is larger','size limit'),('timed out','timeout')]
        reason=next((msg for part,msg in categories if part in error),'no valid MP4')
        logging.warning('Media request declined: %s',reason)
        raise ValueError(reason)

def probe(file):
    return json.loads(run(['ffprobe','-v','error','-protocol_whitelist','file','-f','mov','-show_entries','stream=codec_name,codec_type,width,height:format=duration',str(file),'-of','json'],12))

def prepare(src,folder):
    if not 0<src.stat().st_size<=LIMIT:raise ValueError('size')
    info=probe(src)
    video=next(v for v in info['streams'] if v['codec_type']=='video')
    if video['width']*video['height']>4096*2160 or not 0<float(info['format']['duration'])<=181:raise ValueError('dimensions or duration')
    path=folder/'ready.mp4'
    base=['ffmpeg','-nostdin','-loglevel','error','-xerror','-protocol_whitelist','file','-f','mov','-i']
    run(base+[str(src),'-map','0:v:0','-map','0:a:0?','-map_metadata','-1','-vf',"scale=w='min(720,iw)':h='min(1280,ih)':force_original_aspect_ratio=decrease:force_divisible_by=2,setsar=1",
        '-c:v','libx264','-threads','3','-preset','veryfast','-crf','24','-pix_fmt','yuv420p','-maxrate','1400k','-bufsize','2800k',
        '-c:a','aac','-b:a','112k','-movflags','+faststart',str(path)],180)
    if path.stat().st_size>LIMIT:raise ValueError('output size')
    out=probe(path)
    v=next(v for v in out['streams'] if v['codec_name']=='h264')
    duration=max(1,round(float(out['format']['duration'])))
    run(base+[str(path),'-ss',str(min(1,duration/4)),'-frames:v','1','-q:v','83',str(folder/'cover.webp')])
    run(base+[str(path),'-f','null','-'],90)
    return v['width'],v['height'],duration

def cache(db,kind,item,seed=None):
    code,url,_,text,date=item
    key=hashlib.sha256((kind+':'+code).encode()).hexdigest()[:24]
    if not re.fullmatch('[a-zA-Z0-9_-]{11,20}',code):return False
    with closing(db()) as c:
        prior=c.execute('SELECT hidden,duration FROM posts WHERE id=?',(key,)).fetchone()
        if prior and (prior[0] or prior[1] and (ROOT/(key+'.mp4')).is_file() and (ROOT/(key+'.webp')).is_file()):return False
    if shutil.disk_usage(ROOT).free<int(os.getenv('DISK_RESERVE_MB','2048'))*1024*1024:raise OSError('insufficient disk')
    with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
        folder=Path(tmp)
        src=folder/'input.mp4'
        if seed:shutil.copyfile(seed,src)
        else:extract(url,src)
        with ENCODER:w,h,duration=prepare(src,folder)
        with closing(db()) as c:
            c.execute('BEGIN IMMEDIATE')
            if c.execute('SELECT 1 FROM posts WHERE id=? AND hidden=1',(key,)).fetchone():return False
            os.replace(folder/'cover.webp',ROOT/(key+'.webp'))
            os.replace(folder/'ready.mp4',ROOT/(key+'.mp4'))
            c.execute('''INSERT INTO posts(id,url,source,published,caption,reactions,w,h,duration)
                         VALUES(?,?,?,?,?,0,?,?,?) ON CONFLICT(id) DO UPDATE SET
                         duration=excluded.duration,w=excluded.w,h=excluded.h,caption=excluded.caption''',
                      (key,url,kind,date,text,w,h,duration))
            c.commit()
    return True

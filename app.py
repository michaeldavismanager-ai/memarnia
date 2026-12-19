import hashlib, os, re, sqlite3, time, threading, io, logging
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from flask import Flask, jsonify, send_from_directory, request, abort
import requests
from bs4 import BeautifulSoup
from PIL import Image,ImageOps
import subprocess, json, social, shutil
from waitress import serve

app=Flask(__name__)
app.config['MAX_CONTENT_LENGTH']=4096
os.makedirs('media',exist_ok=True)
RESERVE=int(os.getenv('DISK_RESERVE_MB','2048'))*1024**2
INTERVAL=max(1800,int(os.getenv('IMPORT_INTERVAL','1800')))
state={}
def room():
    return shutil.disk_usage('media').free>RESERVE
sources={'memy_ukr':'Меми українською','ukr_mems':'Меми для відео','memyukr':'Меми','ukrmemy':'Український гумор','ukr_memy':'Меми українською • архів'}
def db():
    con=sqlite3.connect('feed.db',timeout=15)
    con.row_factory=sqlite3.Row
    return con

with closing(db()) as c:
    c.executescript('''
    CREATE TABLE IF NOT EXISTS posts(id TEXT PRIMARY KEY, url TEXT UNIQUE, source TEXT, published TEXT, caption TEXT, reactions INTEGER, w INTEGER, h INTEGER, hidden INTEGER DEFAULT 0);
    CREATE TABLE IF NOT EXISTS likes(id TEXT, visitor TEXT, PRIMARY KEY(id,visitor));
    ''')

    if 'duration' not in [row[1] for row in c.execute('pragma table_info(posts)')]:
        c.execute('ALTER TABLE posts ADD COLUMN duration INTEGER DEFAULT 0')

def parse(html,source):
    for msg in BeautifulSoup(html,'html.parser').select('.tgme_widget_message[data-post]'):
        key=msg['data-post']
        photo=msg.select_one('.tgme_widget_message_photo_wrap')
        video=msg.select_one('video[src]')
        date=msg.select_one('time[datetime]')
        if source=='ukr_memy' and not video:continue
        if not re.fullmatch(source+r'/\d+',key) or not (photo or video) or not date:continue
        link=[None,video["src"]] if video else re.search(r"url\('((?:https://)[^']+)'",photo.get('style',''))
        if not link or not re.match(r'https://[\w.-]+\.(?:cdn-telegram\.org|telesco\.pe)/',link[1]):continue
        desc=msg.select_one('.tgme_widget_message_text')
        caption=desc.get_text(' ',strip=True) if desc else ''
        if re.search('реклама|казино|https?://|ставки|заробіт|промокод',caption,re.I):continue
        if re.search('[ыэъё]',caption,re.I):continue
        if 'Підпишись' in caption:caption=''
        count=sum(int(n) for r in msg.select('.tgme_reaction') for n in re.findall(r'\d+',r.get_text()))
        yield bool(video),link[1],'https://t.me/'+key,source,date['datetime'],caption[:300],count

def fetch(row):
    video,link,url,*meta=row
    try:
        with closing(db()) as c:
            if c.execute('SELECT 1 FROM posts WHERE url=?',(url,)).fetchone():
                c.execute('UPDATE posts SET reactions=? WHERE url=?',(meta[-1],url))
                c.commit()
                return
        if not room():return
        with requests.get(link,timeout=12,stream=True,allow_redirects=False) as r:
            r.raise_for_status()
            data=r.raw.read(24000001 if video else 8000001)
            if len(data)>(24000000 if video else 8000000):return
        duration=0
        if video:
            if data[4:8]!=b'ftyp':return
            key=hashlib.sha256(data).hexdigest()[:24]
            path='media/'+key+'.mp4'
            with open(path,'wb') as out:out.write(data)
            info=json.loads(subprocess.check_output(['ffprobe','-v','error','-protocol_whitelist','file','-f','mov','-show_entries','format=duration','-of','json',path],timeout=8))
            duration=max(1,round(float(info['format']['duration'])))
            data=subprocess.check_output(['ffmpeg','-v','error','-protocol_whitelist','file','-ss','0.3','-f','mov','-i',path,'-frames:v','1','-f','image2pipe','-vcodec','mjpeg','-'],timeout=15)
        im=Image.open(io.BytesIO(data))
        if im.width*im.height>20000000:return
        im=ImageOps.exif_transpose(im).convert('RGB')
        im.thumbnail((1200,1800))
        buf=io.BytesIO()
        im.save(buf,'WEBP',quality=89)
        data=buf.getvalue()
        if not video:key=hashlib.sha256(data).hexdigest()[:24]
        with open('media/'+key+'.webp','wb') as out:out.write(data)
        with closing(db()) as c:
            c.execute('INSERT OR IGNORE INTO posts VALUES (?,?,?,?,?,?,?,?,0,?)',(key,url,*meta,*im.size,duration))
            c.commit()
    except Exception as err:logging.warning('%s: %s',url,type(err).__name__)

def telegram():
    for source in sources:
        try:
            r=requests.get('https://t.me/s/'+source,timeout=15)
            r.raise_for_status()
            rows=list(parse(r.content.decode(),source))
            print(source,len(rows),flush=True)
            with ThreadPoolExecutor(6) as pool:list(pool.map(fetch,rows))
        except Exception:logging.exception(source)

def job(label,work):
    state[label]={'started':int(time.time()),'status':'running'}
    try:
        result=work() if room() else 'disk_low'
        state[label]={**state[label],'finished':int(time.time()),'status':result or 'completed'}
    except Exception as e:
        state[label]={**state[label],'finished':int(time.time()),'status':'failed','error':type(e).__name__}
        logging.warning('Import %s: %s',label,type(e).__name__)

def loop(label,work):
    while True:
        job(label,work)
        time.sleep(INTERVAL)

def jobs():
    return {'telegram':telegram,**social.jobs(db)}

if __name__=='__main__' and 'IMPORT' in os.environ:
    for label,work in jobs().items():job(label,work)
    print(state)
    quit()

@app.get('/healthz')
def health():
    with closing(db()) as c:
        rows=c.execute('SELECT source,COUNT(*) FROM posts WHERE hidden=0 AND duration IS NOT NULL GROUP BY source')
        return jsonify(imports=state.copy(),space_available=room(),counts=dict(rows))

@app.get('/')
def home():return app.send_static_file('index.html')

@app.get('/media/<name>')
def photo(name):
    if not re.fullmatch(r'[0-9a-f]{24}\.(webp|mp4)',name):abort(404)
    with closing(db()) as c:
        if not c.execute('SELECT 1 FROM posts WHERE id=? AND hidden=0',(name[:24],)).fetchone():abort(404)
    return send_from_directory(os.path.abspath('media'),name,max_age=86400)

@app.get('/api/feed')
def feed():
    with closing(db()) as c:
        rows=c.execute('''SELECT posts.*,reactions+(SELECT count(*) FROM likes l WHERE l.id=posts.id) score,
        EXISTS(SELECT 1 FROM likes l WHERE l.id=posts.id AND visitor=?) liked
        FROM posts WHERE hidden=0 AND duration IS NOT NULL ORDER BY published DESC,url DESC LIMIT 2000''',(request.args.get('visitor',''),))
        return jsonify(posts=[dict(r) for r in rows],sources={**social.NAMES,**sources})

@app.post('/api/like/<key>')
def like(key):
    visitor=request.json['visitor']
    if not re.fullmatch('[a-f0-9]{32}',visitor):abort(400)
    with closing(db()) as c:
        if not c.execute('SELECT 1 FROM posts WHERE id=? AND hidden=0',(key,)).fetchone():abort(404)
        if request.json['liked']:c.execute('INSERT OR IGNORE INTO likes VALUES (?,?)',(key,visitor))
        else:c.execute('DELETE FROM likes WHERE id=? AND visitor=?',(key,visitor))
        c.commit()
    return '',204

if __name__=='__main__':
    for label,work in jobs().items():
        threading.Thread(target=loop,args=(label,work),daemon=True).start()
    serve(app,host='0.0.0.0',port=int(os.getenv('PORT',3000)))

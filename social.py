"""Discover Ukrainian short videos and enqueue validated local playback files."""
from datetime import datetime, timezone, timedelta
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import unquote
import json, logging, re
import requests
from bs4 import BeautifulSoup
from clips import cache, extract

NAMES={'tiktok':'TikTok','instagram':'Instagram Reels','youtube':'YouTube Shorts'}
CREATORS=['kvartal95_official','anton_tymoshenko','vlad_shevchenko','dashatm19_']
PAGES=['https://24tv.ua/trends24/','https://24tv.ua/trends24/virusni-trendi_tag10955/','https://fun.24tv.ua/','https://lux.fm/prikoli_t30','https://lux.fm/tvarinki_t32']
UTC=timezone.utc

def fresh(date):
    return datetime.now(UTC)-timedelta(days=30)<=date<=datetime.now(UTC)

def allowed(text):
    return not re.search(r'[ыэёъ]|казино|промокод|ставки|реклама|#ad\b|onlyfans|розіграш|квитки|купуйте|vodafone|mcdonald|@komo|окко|#реклама|знижк|18\+',text,re.I)

def ukrainian(text):
    return allowed(text) and bool(re.search(r'[іїєґ]|\b(що|це|коли|хто|сміх|чому|жарт|смішно|як|такий|гумор|меми)\b',text,re.I))

def humorous(text):
    return bool(re.search('меми|мемчик|мемы|гумор|жарт|сміш|прикол|пароді|комеді|розсмі|кумед|скетч|стендап|єдинийквартал|😂|🤣',text,re.I))

def page(url):
    r=requests.get(url,timeout=12)
    r.raise_for_status()
    return r.content.decode('utf8','replace')

def normalize(kind,row):
    text=(row.get('text') or row.get('caption') or row.get('title') or '').strip()
    if not ukrainian(text) or not humorous(text):return
    if kind=='tiktok':
        if row.get('isSlideshow') or row.get('textLanguage')=='ru':return
        code=str(row['id'])
        author=row['authorMeta']['name']
        if not re.fullmatch(r'\d{18,20}',code) or not re.fullmatch(r'[\w.]+',author):return
        date=datetime.fromtimestamp(int(code)>>32,UTC)
        url=f'https://www.tiktok.com/@{author}/video/{code}'
        cover=row['videoMeta']['coverUrl']
    elif kind=='instagram':
        code=row.get('shortCode','')
        if not re.fullmatch(r'[\w-]{11}',code,re.ASCII) or not (row.get('productType')=='clips' or '/reel/' in row.get('url','')):return
        alphabet='ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_'
        number=sum(alphabet.index(x)*64**i for i,x in enumerate(code[::-1]))
        date=datetime.fromtimestamp(((number>>23)+1314220021721)/1000,UTC)
        url='https://www.instagram.com/reel/'+code+'/'
        cover=row['displayUrl']
    else:
        code=row['id']
        if not re.fullmatch('[a-zA-Z0-9_-]{11}',code):return
        if '/shorts/' not in row.get('url','') and not row.get('isShort') and row.get('type')!='shorts':return
        date=datetime.fromisoformat(row['date'].replace('Z','+00:00'))
        if not date.tzinfo:date=date.replace(tzinfo=UTC)
        url='https://www.youtube.com/shorts/'+code
        cover=row.get('thumbnailUrl') or f'https://i.ytimg.com/vi/{code}/hqdefault.jpg'
    if fresh(date):return code,url,cover,text[:300],date.astimezone(UTC).isoformat()

def editorial():
    articles=set()
    for index in PAGES:
        try:
            for u in re.findall(r'href="(https://(?:24tv\.ua/trends24/|fun\.24tv\.ua/|lux\.fm/fun/)[a-z0-9-]+_n\d+)"',page(index)):
                if re.search(r'memi|memiv|smish|kumed|zhart|trendi-tiktok|rozvesel|pidnimaye-nastrij|kurjoz|parodi',u.rsplit('/',1)[1]):articles.add(u)
        except requests.RequestException:logging.warning('Index unavailable %s',index)
    for u in sorted(articles,key=lambda link:int(link.rsplit('_n',1)[1]),reverse=True)[:20]:
        try:
            raw=page(u)
            title=BeautifulSoup(raw,'html.parser').h1.get_text(strip=True)
            if not ukrainian(title):continue
            html=unquote(raw).replace(r'\u002F','/').replace(r'\u003C','<')
            for code in set(re.findall(r'tiktok\.com/(?:player/v1|@[\w.]+/video)/(\d{19})',html)):
                if not fresh(datetime.fromtimestamp(int(code)>>32,UTC)):continue
                try:
                    tag=BeautifulSoup(page('https://www.tiktok.com/@i/video/'+code),'html.parser').select_one('#__UNIVERSAL_DATA_FOR_REHYDRATION__')
                    v=json.loads(tag.text)['__DEFAULT_SCOPE__']['webapp.video-detail']['itemInfo']['itemStruct']
                    if v['id']!=code or v.get('textLanguage')!='uk' or not allowed(v['desc']):continue
                    pos=html.find(code)
                    context=re.sub(r'<[^>]+>',' ',html[max(0,pos-750):pos]).replace('&nbsp;',' ')
                    caption=v['desc']+' · '+('Кумедні моменти' if humorous(context) else title)
                    yield 'tiktok',dict(id=code,text=caption,authorMeta={'name':v['author']['uniqueId']},videoMeta={'coverUrl':v['video']['cover']})
                except Exception:logging.warning('No TikTok metadata %s',code)
            for code in set(re.findall(r'instagram\.com/(?:[\w.]+/)?reels?/([\w-]{11})',html)):
                embed=BeautifulSoup(page(f'https://www.instagram.com/reel/{code}/embed/'),'html.parser')
                img=embed.select_one('img.EmbeddedMediaImage')
                cap=embed.select_one('.Caption')
                if not img:continue
                if cap and not ukrainian(cap.get_text()):continue
                if cap:title_text=cap.get_text(' ',strip=True)[:165]+' · '+title
                else:title_text=title
                if not cap and not re.search('кот|кіт|пес|собак|тварин|ретривер',title,re.I):continue
                yield 'instagram',dict(shortCode=code,caption=title_text+' · '+('Відеожарт' if cap else 'Візуальний жарт · опис українською'),displayUrl=img['src'],productType='clips')
        except Exception:logging.warning('Could not parse article %s',u)

def shorts_ids(html):
    # A watch URL alone is insufficient. Require a Shorts path or a Shorts renderer.
    pattern=r'(?:/shorts/|"(?:shortsLockupViewModel|reelItemRenderer)".{0,1800}?"videoId"\s*:\s*")([a-zA-Z0-9_-]{11})(?![a-zA-Z0-9_-])'
    return list(dict.fromkeys(re.findall(pattern,html,re.S)))

def short(code):
    html=page('https://www.youtube.com/shorts/'+code)
    b=BeautifulSoup(html,'html.parser')
    title=b.select_one('meta[property="og:title"]')['content']
    date=re.search(r'"(?:publishDate|uploadDate)"\s*:\s*"([^"]+)"',html)
    stamp=date[1] if date else b.select_one('meta[itemprop="datePublished"]')['content']
    return dict(id=code,title=title,date=stamp,isShort=True)

def youtube(db=None):
    seen=set()
    if db is not None:
        from contextlib import closing
        with closing(db()) as c:
            pending=c.execute("SELECT url,caption,published FROM posts WHERE source='youtube' AND duration IS NULL AND hidden=0 ORDER BY published DESC LIMIT 8").fetchall()
        for url,title,date in pending:
            code=url.rsplit('/',1)[-1]
            seen.add(code)
            yield 'youtube',dict(id=code,title=title,date=date,isShort=True)
    for term in ['українські меми #shorts','український гумор #shorts']:
        r=requests.get('https://www.youtube.com/results',params={'search_query':term,'hl':'uk','gl':'UA'},timeout=12)
        r.raise_for_status()
        for code in shorts_ids(r.text)[:8]:
            if code in seen:continue
            seen.add(code)
            try:yield 'youtube',short(code)
            except Exception:logging.warning('Unavailable Shorts metadata %s',code)


    if not seen:raise ValueError('No Shorts found in public search')

def creators():
    for author in CREATORS:
        try:
            videos=extract('https://www.tiktok.com/@'+author)
            for v in videos:
                text=v.get('description') or v.get('title') or ''
                if not ukrainian(text) or (v.get('duration') or 0)>180:continue
                if not humorous(text) and author not in ('kvartal95_official','anton_tymoshenko'):continue
                if author=='anton_tymoshenko':text+=' · Стендап'
                if author=='kvartal95_official':text+=' · Квартал 95 · скетч'
                yield 'tiktok',dict(id=v['id'],text=text,authorMeta={'name':author},videoMeta={'coverUrl':''})
        except Exception as e:logging.warning('Profile %s: %s',author,type(e).__name__)

def jobs(db):
    def collect(job):
        label,source=job
        count=0
        found=failed=0
        try:
            for kind,row in source():
                try:
                    item=normalize(kind,row)
                    if not item:continue
                    found+=1
                    if cache(db,kind,item):
                        count+=1
                        print('Ready',kind,item[0],flush=True)
                        if count>=4:break
                except Exception as e:
                    failed+=1
                    logging.warning('Unavailable %s: %s',kind,type(e).__name__)
                    if kind=='youtube' and str(e) in ('verification required','login required','rate limited'):
                        return {'matched':found,'imported':count,'unavailable':failed,'paused':str(e)}
        except requests.HTTPError as e:
            return 'http_'+str(e.response.status_code)
        print(label,'imported',count,flush=True)
        return {'matched':found,'imported':count,'unavailable':failed}
    return {name:lambda pair=(name,source):collect(pair) for name,source in
            [('editorial',editorial),('youtube',lambda:youtube(db)),('creators',creators)]}

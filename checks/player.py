"""Manual end-to-end smoke test, using the runner's Chrome and public Pages site."""
import os
from playwright.sync_api import sync_playwright
from urllib.parse import urlparse
import time

owner,repo=os.environ['GITHUB_REPOSITORY'].split('/')
site=f'https://{owner.lower()}.github.io/{repo}/'
results=[]
with sync_playwright() as pw:
    browser=pw.chromium.launch(channel='chrome',headless=True)
    page=browser.new_page(viewport={'width':390,'height':844})
    page.set_default_timeout(12000)
    page.goto(site,wait_until='domcontentloaded')
    page.wait_for_selector('article')
    page.select_option('#source','youtube')
    cards=page.locator('article .pic')
    print('Shorts:',cards.count())
    for i in range(min(4,cards.count())):
        card=cards.nth(i)
        key=card.get_attribute('data-id')
        card.click()
        verdict='no playback confirmed'
        try:
            page.wait_for_selector('dialog video, dialog iframe')
            if page.locator('dialog iframe').count():
                frame=page.locator('dialog iframe').element_handle().content_frame()
            else:
                frame=page.main_frame
            frame.wait_for_selector('video',state='attached')
            video=frame.locator('video').first
            video.evaluate('v=>{v.muted=true; v.play().catch(()=>{})}')
            start=video.evaluate('v=>v.currentTime')
            frame.wait_for_function('''start=>{
              const v=document.querySelector('video')
              return v && v.videoWidth>0 && v.currentTime>start+1 && v.getVideoPlaybackQuality().totalVideoFrames>4
            }''',arg=start,timeout=15000)
            verdict=video.evaluate("v=>'OK '+v.currentTime.toFixed(1)+'s, frames '+v.getVideoPlaybackQuality().totalVideoFrames")
        except Exception as ex:
            print('Player check',type(ex).__name__)
            if frame:
                print(frame.locator('body').inner_text(timeout=2500)[:210].replace('::',''))
        finally:
            results.append((key,verdict))
            print(key,verdict,flush=True)
            page.locator('dialog button[title="Закрити"]').click()
    browser.close()
with open(os.environ['GITHUB_STEP_SUMMARY'],'a') as f:
    print('## Перевірка відтворення YouTube Shorts',file=f)
    for key,result in results:print(f'- [Відео]({site}#{key}) — {result}',file=f)
if not results or any(not r.startswith('OK') for k,r in results):
    raise SystemExit('Could not confirm all Shorts in this browser')

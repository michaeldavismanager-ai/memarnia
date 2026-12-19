import unittest
from unittest.mock import patch,Mock
from datetime import datetime,timezone
import social

class DeploymentTests(unittest.TestCase):
    def test_shorts_search_and_queue(self):
        stamp=datetime.now(timezone.utc).isoformat()
        search=Mock(text='/shorts/abcdefghijk /shorts/abcdefghijk')
        markup='<meta property="og:title" content="Українські меми"><meta itemprop="datePublished" content="'+stamp+'">'
        with patch('builtins.print'),patch('social.requests.get',return_value=search),patch('social.page',return_value=markup),patch('social.cache',return_value=True) as cache:
            stats=social.jobs(None)['youtube']()
            self.assertEqual(stats,dict(matched=1,imported=1,unavailable=0))
            self.assertEqual(cache.call_args.args[2][1],'https://www.youtube.com/shorts/abcdefghijk')
    def test_shorts_blocked(self):
        import requests
        response=requests.Response()
        response.status_code=403
        with patch('social.requests.get',return_value=response):
            self.assertEqual(social.jobs(None)['youtube'](),'http_403')

    def test_old_short_with_only_cover_is_retried(self):
        import tempfile,sqlite3,hashlib
        from pathlib import Path
        import clips
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)
            db=lambda:sqlite3.connect(folder/'feed.db')
            code='example_123'
            key=hashlib.sha256(('youtube:'+code).encode()).hexdigest()[:24]
            url='https://www.youtube.com/shorts/'+code
            with db() as c:
                c.execute('create table posts(id,hidden,duration,source,url,caption,published)')
                c.execute("insert into posts values(?,0,NULL,'youtube',?,?,?)",(key,url,'Українські меми',datetime.now(timezone.utc).isoformat()))
            (folder/(key+'.webp')).write_bytes(b'old cover')
            kind,row=next(social.youtube(db))
            with patch('clips.ROOT',folder),patch('clips.extract',side_effect=ValueError('verification required')) as extract:
                with self.assertRaises(ValueError):
                    clips.cache(db,kind,social.normalize(kind,row))
                extract.assert_called_once()
            self.assertFalse((folder/(key+'.mp4')).exists())

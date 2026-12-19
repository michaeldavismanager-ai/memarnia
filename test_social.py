import unittest
from datetime import datetime,timedelta,timezone
from social import normalize

class VideoTests(unittest.TestCase):
    def test_sources(self):
        now=datetime.now(timezone.utc)-timedelta(hours=2)
        text='Кумедні українські меми'
        tt=dict(id=str(int(now.timestamp())<<32),text=text,authorMeta={'name':'author'},videoMeta={'coverUrl':'cover'})
        self.assertIn('/@author/video/',normalize('tiktok',tt)[1])
        self.assertIsNone(normalize('tiktok',dict(tt,textLanguage='ru')))
        alphabet='ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_'
        number=(int(now.timestamp()*1000)-1314220021721)<<23
        code=''.join(alphabet[(number>>(6*i))%64] for i in reversed(range(11)))
        ig=dict(shortCode=code,caption=text,productType='clips',displayUrl='cover')
        self.assertIn('/reel/',normalize('instagram',ig)[1])
        self.assertIsNone(normalize('instagram',dict(ig,productType='feed')))
        yt=dict(id='example_123',title=text,isShort=True,date=now.isoformat())
        self.assertIn('/shorts/',normalize('youtube',yt)[1])
        for fields in [dict(isShort=False),dict(title='Funny cats'),dict(title='реклама '+text),dict(date=(now-timedelta(days=31)).isoformat()),dict(id='unsafe/url!')]:
            self.assertIsNone(normalize('youtube',dict(yt,**fields)))

    def test_short_discovery(self):
        from social import shorts_ids
        html='/watch?v=12345678901 /shorts/example_123 /shorts/example_123 "reelItemRenderer":{"videoId":"abcdefghijk"}'
        self.assertEqual(shorts_ids(html),['example_123','abcdefghijk'])

    def test_failed_conversion_stays_out_of_feed(self):
        import tempfile, sqlite3
        from pathlib import Path
        from unittest.mock import patch
        from clips import cache
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            db=lambda:sqlite3.connect(root/'test.db')
            with db() as c:c.execute('create table posts(id,hidden,duration)')
            with patch('clips.ROOT',root), patch('clips.extract',side_effect=OSError):
                with self.assertRaises(OSError):
                    cache(db,'youtube',('example_123','https://www.youtube.com/shorts/example_123','','',''))
            with db() as c:self.assertEqual(c.execute('select count(*) from posts').fetchone()[0],0)
            self.assertEqual(list(root.glob('*.mp4')),[])

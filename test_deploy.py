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

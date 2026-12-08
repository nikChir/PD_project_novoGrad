"""Full HTTP smoke tests using only the Python standard library."""
from contextlib import closing
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
from http.server import ThreadingHTTPServer
from urllib.request import Request, urlopen
from urllib.error import HTTPError

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import app
from matching import RoadMatcher


class HTTPFlowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory()
        cls.db_patch=patch.object(app,'DB_PATH',Path(cls.tmp.name)/'decisions.sqlite3')
        cls.db_patch.start()
        app.init_db()
        cls.matcher=RoadMatcher()
        app.Handler.matcher=cls.matcher
        cls.server=ThreadingHTTPServer(('127.0.0.1',0),app.Handler)
        cls.thread=threading.Thread(target=cls.server.serve_forever,daemon=True)
        cls.thread.start()
        cls.base=f'http://127.0.0.1:{cls.server.server_address[1]}'

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown();cls.server.server_close();cls.thread.join(timeout=3)
        cls.db_patch.stop();cls.tmp.cleanup()
        with app.PENDING_LOCK:
            app.PENDING.clear()

    def call(self,path,payload=None):
        body=None if payload is None else json.dumps(payload).encode('utf-8')
        req=Request(self.base+path,data=body,headers={'Content-Type':'application/json'} if body else {},method='POST' if body else 'GET')
        with urlopen(req,timeout=10) as r:
            return r.status,json.loads(r.read()) if path!='/index.html' else None

    def match_demo(self,rid):
        d=self.matcher.example_report(rid)
        return self.call('/api/match',d)[1]

    def test_http_status_and_frontpage(self):
        status,body=self.call('/api/status')
        self.assertEqual(status,200);self.assertEqual(body['status'],'ready')
        with urlopen(self.base+'/',timeout=10) as r:
            self.assertEqual(r.status,200)
            self.assertIn(b'One problem, one crew visit',r.read())

    def test_typical_and_return_via_http(self):
        typical=self.match_demo('R0505848')
        self.assertEqual(typical['candidates'][0]['match_type'],'duplicate_candidate')
        hard=self.match_demo('R0557638')
        self.assertEqual(hard['candidates'][0]['match_type'],'return_candidate')

    def test_failure_rejected_and_saved_once(self):
        r=self.match_demo('R0499041')
        payload={'token':r['token'],'old_report_id':'R0491344','decision':'reject','reviewer':'QA reviewer','comment':'Pothole and sunken manhole are different objects'}
        status,data=self.call('/api/decision',payload)
        self.assertTrue(data['saved'])
        history=self.call('/api/history')[1]
        self.assertTrue(any(x['decision']=='reject' and x['old_report_id']=='R0491344' for x in history))
        # One search session must not silently write repeated decisions.
        req=Request(self.base+'/api/decision',data=json.dumps(payload).encode('utf-8'),headers={'Content-Type':'application/json'},method='POST')
        with self.assertRaises(HTTPError) as ex:
            urlopen(req,timeout=10)
        self.assertEqual(ex.exception.code,400)

    def test_approve_and_needs_review_are_logged(self):
        cases=[('R0505848','R0504789','approve'),('R0557638','R0544242','needs_review')]
        for new_id,old_id,action in cases:
            with self.subTest(action=action):
                result=self.match_demo(new_id)
                status,body=self.call('/api/decision',{
                    'token':result['token'],
                    'old_report_id':old_id,
                    'decision':action,
                    'reviewer':'Demo analyst',
                    'comment':'Reviewed location, dates and texts',
                })
                self.assertEqual(status,200)
                self.assertTrue(body['saved'])
                self.assertTrue(any(x['decision']==action and x['new_report_id']==new_id
                                    for x in self.call('/api/history')[1]))

    def test_invalid_input_never_approves(self):
        d=self.matcher.example_report('R0505848');d['lat']=''
        status,r=self.call('/api/match',d)
        self.assertEqual(status,200)
        self.assertEqual(r['status'],'needs_manual_review')
        self.assertEqual(r['candidates'],[])

if __name__=='__main__':unittest.main()

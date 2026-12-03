import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(os.environ.get('BAOKUAN_TEST_RUNTIME') or Path(__file__).resolve().parents[1] / 'runtime')
sys.path.insert(0,str(ROOT))
import radar,workbench,monitor,dy_worker

class PortraitTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.previous=radar.DATA;radar.DATA=Path(self.tmp.name)
        self.db=radar.connect()
        self.creator=monitor.add_creator(self.db,{'profile_id':'legacy','url':'https://www.douyin.com/user/MS4wLjABabcdefghi'})
        self.id=self.creator['id'];self.uid='MS4wLjABabcdefghi'
    def tearDown(self):
        self.db.close();radar.DATA=self.previous;self.tmp.cleanup()

    def test_profile_must_match_creator(self):
        user={'sec_uid':self.uid,'nickname':'测试博主','avatar_thumb':{'url_list':['https://p3-pc.douyinpic.com/a.jpeg']}}
        self.assertEqual(dy_worker.creator_profile(user,self.uid)['name'],'测试博主')
        self.assertIsNone(dy_worker.creator_profile(user,'MS4wLjABother'))
        self.assertIsNone(dy_worker.creator_profile({'nickname':'未知'},self.uid))
        self.assertEqual(dy_worker.creator_profile({'nickname':'已核对'},self.uid,self.uid)['name'],'已核对')

    def test_public_image_is_local_and_failure_preserves_it(self):
        class Response:
            def __init__(self,data):self.data=data
            def __enter__(self):return self
            def __exit__(self,*args):pass
            def read(self,limit):return self.data
        class Opener:
            def __init__(self,data):self.data=data
            def open(self,*args,**kw):return Response(self.data)
        url='https://p3-pc.douyinpic.com/a.jpeg'
        with patch.object(monitor,'avatar_url_allowed',return_value=True),patch.object(monitor.urllib.request,'build_opener',return_value=Opener(b'\xff\xd8\xfftest')):
            self.assertTrue(monitor.save_avatar(self.db,self.id,url))
        before=monitor.avatar(self.db,'legacy',self.id)
        self.assertEqual((before['mime'],bytes(before['image'])),('image/jpeg',b'\xff\xd8\xfftest'))
        self.assertTrue(monitor.creators(self.db,'legacy')[0]['avatar_at'])
        with patch.object(monitor,'avatar_url_allowed',return_value=True),patch.object(monitor.urllib.request,'build_opener',return_value=Opener(b'<svg>bad</svg>')):
            self.assertFalse(monitor.save_avatar(self.db,self.id,url))
        self.assertEqual(bytes(monitor.avatar(self.db,'legacy',self.id)['image']),b'\xff\xd8\xfftest')
        with self.assertRaises(ValueError):monitor.avatar(self.db,'missing',self.id)

    def test_avatar_network_allowlist_blocks_unknown_hosts_and_private_ip(self):
        global_address=[(2,1,6,'',('8.8.8.8',443))]
        local_address=[(2,1,6,'',('127.0.0.1',443))]
        with patch.object(monitor.socket,'getaddrinfo',return_value=global_address):
            self.assertTrue(monitor.avatar_url_allowed('https://p3-pc.douyinpic.com/avatar.jpeg'))
            for url in ('http://p3-pc.douyinpic.com/avatar.jpeg','https://evil.test/avatar','https://p3-pc.douyinpic.com.evil.test/a','https://user@p3-pc.douyinpic.com/a'):
                self.assertFalse(monitor.avatar_url_allowed(url))
        with patch.object(monitor.socket,'getaddrinfo',return_value=local_address):
            self.assertFalse(monitor.avatar_url_allowed('https://p3-pc.douyinpic.com/a'))

    def test_profile_only_does_not_claim_video_scan_complete(self):
        response={'ok':True,'items':[],'complete':False,'resolved_url':self.creator['url'],
                  'profile':{'name':'真实昵称','avatar_url':'https://p3-pc.douyinpic.com/a'}}
        with patch.object(monitor,'save_avatar',return_value=True):
            msg=monitor.scan_creator(self.db,self.id,'legacy',reader=lambda *_:response,at=2000)
        updated=monitor.creator(self.db,self.id,'legacy')
        self.assertEqual(updated['display_name'],'真实昵称');self.assertIsNone(updated['last_complete'])
        self.assertIn('暂时没有读取',updated['last_error']);self.assertIn('0 条新增',msg)

    def test_selecting_creator_filters_videos_without_losing_others(self):
        other=monitor.add_creator(self.db,{'profile_id':'legacy','url':'https://www.douyin.com/user/MS4wLjABotherabcdef'})
        for cid,vid in ((self.id,'11111111111'),(other['id'],'22222222222')):
            workbench.save_public_items(self.db,'legacy',[{'aweme_id':vid,'desc':'测试作品','author':'博主','likes':1}],'测试')
            self.db.execute("insert into monitored_videos(creator_id,video_id,first_seen,state) values(?,?,1000,'history')",(cid,vid))
        self.db.commit()
        all_items=workbench.list_refs(self.db,'legacy',scope='tracked')['items']
        only=workbench.list_refs(self.db,'legacy',scope='tracked',creator_id=self.id)['items']
        self.assertEqual(len(all_items),2);self.assertEqual([r['id'] for r in only],['11111111111'])
        with self.assertRaises(ValueError):workbench.list_refs(self.db,'legacy',scope='tracked',creator_id='unknown')

if __name__=='__main__':unittest.main()

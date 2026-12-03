import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
sys.path.insert(0, os.environ.get('BAOKUAN_TEST_RUNTIME') or str(Path(__file__).resolve().parents[1] / 'runtime'))
import radar,workbench,latest,collection,car_comments,qovia

class LatestTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.old=radar.DATA;radar.DATA=Path(self.tmp.name);self.db=radar.connect()
  self.uid='MS4wLjABAAAA'+('a'*25);self.cid='creator1';self.vid='7700000000000000001';self.now=time.time()
  self.db.execute('insert into monitored_creators(id,profile_id,url,display_name,added_epoch) values(?,?,?,?,?)',(self.cid,'legacy','https://www.douyin.com/user/'+self.uid,'真实博主',self.now));self.db.commit();latest.init_schema(self.db)
 def tearDown(self):self.db.close();radar.DATA=self.old;self.tmp.cleanup()
 def item(self,vid=None,epoch=None,kind='video',uid=None):
  from datetime import datetime,timezone
  return {'text':'家庭选车空间测试','author':{'sec_uid':uid or self.uid,'nickname':'真实博主'},'metrics':{'likes':12000,'comments':4},'extra':{'source_id':vid or self.vid,'published_at':datetime.fromtimestamp(epoch or self.now-60,timezone.utc).isoformat(),'content_type':kind,'video_dur_s':120}}
 def seed(self):
  radar.put(self.db,'latest_only',True);latest.accept(self.db,self.cid,latest.select_latest([self.item()],self.uid));return self.vid
 def comments(self):
  self.seed();rows=[{'id':'123456','text':'后排坐三个人会不会挤？','likes':5,'replies':8},{'id':'123457','text':'后排空间够不够坐三个成年人？','likes':3,'replies':2},{'id':'123458','text':'姐姐好漂亮啊','likes':100,'replies':0}]
  self.db.execute("insert into reference_evidence(profile_id,video_id,status,requested_at,updated_at,comments,comments_status) values('legacy',?,'materials',0,'now',?,'sample')",(self.vid,json.dumps(rows,ensure_ascii=False)));self.db.commit()
  return {'vehicle_context':'这款家用车的后排空间','topics':[{'question':'后排坐三个成年人挤不挤？','shoot':'实际让三位成年人坐后排，展示肩部空间。','opening':'一家人用车，后排坐三个人够不够？','comment_ids':['123456','123457']}]}
 def test_select_ignores_pinned_photos_wrong_creator_and_future(self):
  rows=[self.item('7700000000000000002',self.now-100000),self.item('7700000000000000003',self.now-10,'image'),self.item('7700000000000000004',self.now-1,uid='wrong'),self.item('7700000000000000005',self.now+10000),self.item()]
  self.assertEqual(latest.select_latest(rows,self.uid)['aweme_id'],self.vid)
 def test_latest_replacement_is_only_active_list_and_queue(self):
  self.seed();new=latest.select_latest([self.item('7700000000000000006',self.now)],self.uid);latest.accept(self.db,self.cid,new)
  collection.queue_all(self.db)
  self.assertEqual([r['id'] for r in workbench.list_refs(self.db,'legacy',scope='all')['items']],[new['aweme_id']])
  self.assertEqual(self.db.execute("select count(*) from collection_jobs where status!='archived'").fetchone()[0],1)
  with self.assertRaises(ValueError):collection.enqueue(self.db,self.vid)
 def test_reset_requires_real_backup_preserves_followed_creators(self):
  self.seed()
  with self.assertRaises(ValueError):latest.reset_content(self.db,Path(self.tmp.name)/'missing')
  backup=Path(self.tmp.name)/'backup.sqlite3';target=sqlite3.connect(backup);self.db.backup(target);target.close();latest.reset_content(self.db,backup)
  self.assertEqual(self.db.execute('select count(*) from videos').fetchone()[0],0)
  self.assertEqual(self.db.execute('select count(*) from monitored_creators').fetchone()[0],1)
  self.assertEqual(radar.setting(self.db,'min_likes'),10000)
  self.assertEqual(radar.setting(self.db,'latest_only'),True)
 def test_comment_counts_are_computed_and_topic_save_idempotent(self):
  doc=self.comments();r=car_comments.generate(self.db,self.vid,lambda _:doc);t=r['topics'][0]
  self.assertEqual((t['comment_count'],t['likes'],t['replies']),(2,8,10));self.assertEqual(r['ignored_count'],1)
  a=latest.save_topic(self.db,'legacy',self.vid,0);b=latest.save_topic(self.db,'legacy',self.vid,0);self.assertEqual(a['id'],b['id'])
  self.assertEqual(self.db.execute('select count(*) from production_topics').fetchone()[0],1)
 def test_invented_or_duplicate_comments_rejected(self):
  doc=self.comments();source=car_comments.material(self.db,self.vid)
  doc['topics'][0]['comment_ids']=['999999']
  with self.assertRaises(ValueError):car_comments.validate(doc,source)
  doc['topics'][0]['comment_ids']=['123456','123456']
  with self.assertRaises(ValueError):car_comments.validate(doc,source)
 def test_comment_edit_makes_old_report_stale(self):
  doc=self.comments();car_comments.generate(self.db,self.vid,lambda _:doc)
  self.db.execute("update videos set transcript='新的逐字稿' where aweme_id=?",(self.vid,));self.db.commit()
  self.assertEqual(car_comments.get(self.db,self.vid)['status'],'stale')
 def test_comment_pages_deduplicated_and_partial_retained(self):
  def call(path,params,token):
   if params['cursor']==0:return {'items':[{'cid':'123456','text':'实际续航多少公里？','likes':3,'reply_count':2}],'cursor':50,'has_more':True}
   return {'items':[{'cid':'123456','text':'实际续航多少公里？','likes':3,'reply_count':2},{'cid':'123457','text':'冬天续航缩水多少？','likes':4}],'cursor':100,'has_more':False}
  r=qovia.comment_sample(self.vid,call,'fixture');self.assertEqual(len(r['comments']),2);self.assertEqual(r['pages'],2)
 def test_stale_latest_video_not_home_recommendation(self):
  doc=self.comments();car_comments.generate(self.db,self.vid,lambda _:doc)
  self.db.execute('update latest_creator_slots set published_epoch=?',(self.now-31*86400,));self.db.commit()
  self.assertEqual(latest.recommendations(self.db,'legacy'),[])

if __name__=='__main__':unittest.main()

class RobustnessTests(LatestTests):
 def test_alias_ids_mapped_only_once_in_real_generation_flow(self):
  doc=self.comments()
  def model(db,prompt,schema,**kwargs):
   if schema=='comment-grounding.json':return {'groups':[{'index':0,'comment_ids':['123456','123457']}]}
   output=dict(doc,topics=[dict(doc['topics'][0],comment_ids=['10001','10002'])])
   return kwargs['check'](output)
  with patch.object(radar,'model_json',side_effect=model):r=car_comments.generate(self.db,self.vid)
  self.assertEqual(r['topics'][0]['comment_ids'],['123456','123457'])
 def test_topic_cannot_claim_unrelated_comment_as_evidence(self):
  doc=self.comments();doc['topics'][0]['question']='这辆车支持多少功率的快充？'
  with self.assertRaises(ValueError):car_comments.validate(doc,car_comments.material(self.db,self.vid))
 def test_a_changed_transcript_invalidates_old_comment_recommendations(self):
  doc=self.comments();car_comments.generate(self.db,self.vid,lambda _:doc)
  self.db.execute("update videos set transcript='更新过的文字稿' where aweme_id=?",(self.vid,));self.db.commit()
  self.assertEqual(car_comments.get(self.db,self.vid)['status'],'stale')
  self.assertEqual(car_comments.get(self.db,self.vid)['topics'],[])
 def test_notification_only_at_third_consecutive_failure(self):
  with patch.object(radar,'notify') as notify:
   for _ in range(4):latest.record_failure(self.db,self.cid,'读取失败')
  self.assertEqual(notify.call_count,1)
  self.assertGreater(self.db.execute('select next_attempt from latest_creator_slots').fetchone()[0],self.now+3500)
 def test_corrupt_backup_is_rejected(self):
  bad=Path(self.tmp.name)/'fake.sqlite3';bad.write_bytes(b'x'*4096)
  with self.assertRaises(ValueError):latest.reset_content(self.db,bad)
 def test_comment_pages_deduplicate_and_keep_valid_part_on_block(self):
  calls=[]
  def request(path,params,token):
   calls.append(params)
   if len(calls)==1:return {'items':[{'cid':'123456','text':'后排空间够吗','likes':4,'reply_count':2}],'cursor':50,'has_more':True}
   raise qovia.QoviaError('BALANCE','没有可用额度')
  result=qovia.comment_sample(self.vid,requester=request,token='fixture',pages=4)
  self.assertEqual(calls,[{'item_id':self.vid,'cursor':0,'count':50},{'item_id':self.vid,'cursor':50,'count':50}])
  self.assertEqual(len(result['comments']),1);self.assertTrue(result['received']);self.assertEqual(result['global_error']['code'],'BALANCE')
 def test_keyword_or_political_meme_is_not_a_car_question(self):
  self.assertFalse(car_comments.candidate({'text':'我们都是李鸿章，我们买什么车？'}))
  self.assertFalse(car_comments.candidate({'text':'这车的博主好漂亮'}))
  self.assertTrue(car_comments.candidate({'text':'后排坐三个成年人挤不挤？'}))

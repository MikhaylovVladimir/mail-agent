import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from gmail_local_index import scan

class ApiError(Exception):
    def __init__(self,status):self.resp=SimpleNamespace(status=status)

class Call:
    def __init__(self,fn):self.fn=fn
    def execute(self):return self.fn()

def raw(mid,date,labels=None):
    return {'id':mid,'internalDate':str(date),'labelIds':labels or ['INBOX'],
            'payload':{'headers':[{'name':'From','value':'Alice <alice@example.invalid>'},
                                  {'name':'Subject','value':'Тема'}]}}

class FakeGmail:
    def __init__(self):
        self.items={'a':raw('a',100),'b':raw('b',200)}
        self.events=[];self.cursor='1';self.gets=[];self.lists=0;self.expire=False;self.fail_get=None
    def users(self):return self
    def messages(self):return self
    def history(self):return self
    def getProfile(self,**kwargs):return Call(lambda:{'emailAddress':'owner@example.invalid','historyId':self.cursor})
    def list(self,**kwargs):
        if 'startHistoryId' in kwargs:
            def history():
                if self.expire:
                    self.expire=False;raise ApiError(404)
                return {'history':self.events,'historyId':self.cursor}
            return Call(history)
        def listing():
            self.lists+=1
            return {'messages':[{'id':k} for k,v in self.items.items() if not set(v['labelIds']) & {'SPAM','TRASH'}]}
        return Call(listing)
    def get(self,**kwargs):
        def get():
            mid=kwargs['id'];self.gets.append(mid)
            if self.fail_get==mid:raise ApiError(403)
            if mid not in self.items:raise ApiError(404)
            return self.items[mid].copy()
        return Call(get)

def execute(request,stop=None):return request.execute()

class GmailIndexTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.gmail=FakeGmail()
    def scan(self,limit=500):return scan(self.gmail,'owner@example.invalid',self.root,limit,execute)
    def test_first_scan_fetches_mail_next_scan_fetches_only_new_message(self):
        first,complete,notes=self.scan()
        self.assertTrue(complete);self.assertEqual({m['id'] for m in first},{'a','b'})
        self.assertCountEqual(self.gmail.gets,['a','b'])
        self.gmail.gets.clear();self.gmail.items['c']=raw('c',300);self.gmail.cursor='2'
        self.gmail.events=[{'messagesAdded':[{'message':{'id':'c'}}]}]
        second,complete,notes=self.scan()
        self.assertEqual([m['id'] for m in second],['c','b','a'])
        self.assertEqual(self.gmail.gets,['c']);self.assertEqual(self.gmail.lists,1)
    def test_unchanged_mail_is_not_fetched_again(self):
        self.scan();self.gmail.gets.clear();self.gmail.events=[]
        self.assertTrue(self.scan()[1]);self.assertEqual(self.gmail.gets,[]);self.assertEqual(self.gmail.lists,1)
    def test_deleted_and_spam_messages_disappear(self):
        self.scan();self.gmail.items.pop('a');self.gmail.items['b']=raw('b',200,['SPAM'])
        self.gmail.cursor='2';self.gmail.events=[{'messagesDeleted':[{'message':{'id':'a'}}],
            'labelsAdded':[{'message':{'id':'b'}}]}]
        data,complete,notes=self.scan();self.assertTrue(complete);self.assertEqual(data,[])
    def test_expired_cursor_forces_full_rebuild(self):
        self.scan();self.gmail.gets.clear();self.gmail.expire=True;self.gmail.events=[]
        data,complete,notes=self.scan();self.assertTrue(complete)
        self.assertCountEqual(self.gmail.gets,['a','b']);self.assertEqual(self.gmail.lists,2)
    def test_incomplete_scan_is_not_cached_as_complete(self):
        data,complete,notes=self.scan(limit=1)
        self.assertFalse(complete);self.assertEqual(len(data),1)
        path=next(self.root.glob('*.json'))
        self.assertFalse(json.loads(path.read_text(encoding='utf-8'))['complete'])
        self.gmail.gets.clear()
        data,complete,notes=self.scan(limit=1)
        self.assertFalse(complete);self.assertEqual(len(data),1);self.assertEqual(self.gmail.gets,[])
    def test_partial_index_refills_after_message_deleted(self):
        first,complete,notes=self.scan(limit=1)
        removed=first[0]['id'];self.gmail.items.pop(removed)
        self.gmail.cursor='2';self.gmail.events=[{'messagesDeleted':[{'message':{'id':removed}}]}]
        data,complete,notes=self.scan(limit=1)
        self.assertTrue(complete);self.assertEqual(len(data),1);self.assertNotEqual(data[0]['id'],removed)
    def test_corrupt_cache_is_rebuilt(self):
        self.scan();next(self.root.glob('*.json')).write_text('{bad',encoding='utf-8')
        self.gmail.gets.clear();self.scan();self.assertCountEqual(self.gmail.gets,['a','b'])
    def test_wrong_mailbox_is_rejected(self):
        with self.assertRaisesRegex(ValueError,'не совпадает'):
            scan(self.gmail,'other@example.invalid',self.root,500,execute)
        self.assertFalse(list(self.root.glob('*.json')))
    def test_failed_update_preserves_previous_index(self):
        self.scan();path=next(self.root.glob('*.json'));before=path.read_bytes()
        self.gmail.items['c']=raw('c',300);self.gmail.fail_get='c'
        self.gmail.events=[{'messagesAdded':[{'message':{'id':'c'}}]}]
        with self.assertRaises(ApiError):self.scan()
        self.assertEqual(path.read_bytes(),before)
    def test_chat_search_reads_index_and_does_not_fetch_unchanged_messages(self):
        from chat_search import GmailSearch
        first=GmailSearch(self.gmail,'owner@example.invalid',self.root).scan()
        self.assertTrue(first.complete);self.assertEqual(len(first.messages),2)
        self.assertEqual(first.messages[0].sender,'Alice <alice@example.invalid>')
        self.gmail.gets.clear()
        second=GmailSearch(self.gmail,'owner@example.invalid',self.root).scan()
        self.assertTrue(second.complete);self.assertEqual(len(second.messages),2)
        self.assertEqual(self.gmail.gets,[])
    def test_progress_does_not_count_same_mail_twice(self):
        from chat_search import GmailSearch
        progress=[]
        GmailSearch(self.gmail,'owner@example.invalid',self.root).scan(progress=progress.append)
        self.assertEqual(progress,[1,2])

if __name__=='__main__':unittest.main()

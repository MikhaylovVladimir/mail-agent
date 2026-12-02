import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image
from catalog import Catalog
from chat_agent import run
from chat_images import import_file,similar_images,analyze_image
from chat_search import DemoSearch
from contacts import Contacts
from demo_exchange import DemoExchangeProvider
from mail_index import initial_index,marker_path
from mail_provider import Mail

class MailSkillTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.provider=DemoExchangeProvider(self.root/'demo')
        self.adapter=DemoSearch(self.provider);self.stop=threading.Event();self.log=[]
    def test_first_connection_builds_catalog_without_modifying_mail(self):
        folder=self.root/'files';initial_index(self.adapter,folder,self.root,self.stop,self.log.append)
        self.assertEqual(len(Catalog(folder).search('бумаг')),1)
        self.assertEqual(self.provider.state,{})
        self.assertTrue(marker_path(self.root,self.adapter,folder).exists())
        with patch.object(self.adapter,'scan',side_effect=AssertionError('already completed')):
            initial_index(self.adapter,folder,self.root,self.stop,self.log.append)
    def test_cancel_does_not_mark_complete_and_retry_works(self):
        folder=self.root/'files';self.stop.set()
        initial_index(self.adapter,folder,self.root,self.stop,self.log.append)
        self.assertFalse(marker_path(self.root,self.adapter,folder).exists())
        self.stop.clear();initial_index(self.adapter,folder,self.root,self.stop,self.log.append)
        self.assertTrue(marker_path(self.root,self.adapter,folder).exists())
    def test_initial_index_scans_more_than_500_messages_and_reports_progress(self):
        for i in range(510): self.provider.messages[str(i)]=Mail(str(i),'a@example.invalid','тема','текст')
        initial_index(self.adapter,self.root/'files',self.root,self.stop,self.log.append)
        data=json.loads(marker_path(self.root,self.adapter,self.root/'files').read_text(encoding='utf-8'))
        self.assertEqual(data['messages'],513)
        self.assertTrue(any('500' in line for line in self.log))
    def test_import_and_find_matching_image_preserves_original(self):
        source=self.root/'photo.png';Image.new('RGB',(20,20),'red').save(source)
        other=self.root/'other.png';Image.new('RGB',(20,20),'red').save(other)
        folder=self.root/'files';first=import_file(source,folder);second=import_file(other,folder)
        self.assertTrue(source.exists());self.assertNotEqual(first,second)
        self.assertEqual(similar_images(first,folder)[0][1]['name'],'other.png')
    def test_model_endpoint_rejects_nonlocal_address(self):
        with self.assertRaisesRegex(ValueError,'локальный'):
            analyze_image('unused.png','Что на фото?','http://example.com/v1','x')
    def test_overview_is_read_only_and_has_mail_sources(self):
        plan=json.dumps({'action':'overview'},ensure_ascii=False)
        response=run('Покажи последние письма','',lambda *args:plan,'local','test',self.provider,None,'',Contacts(self.root/'contacts.sqlite3'))
        self.assertIn('supplier@example.invalid',response.text);self.assertIn('Счёт за поставку бумаги',response.text)
        self.assertEqual(self.provider.state,{})
    def test_general_conversation_does_not_read_mail(self):
        calls=iter([json.dumps({'action':'chat'}),'Привет! Я помогу с почтой.'])
        response=run('Привет','',lambda *args:next(calls),'local','test',None,None,'',Contacts(self.root/'contacts.sqlite3'))
        self.assertIn('Привет',response.text)
    def test_selected_picture_satisfies_request_for_file(self):
        plan=json.dumps({'action':'draft','query':''})
        response=run('Напиши buyer@example.invalid и приложи файл','',lambda *args:plan,'local','test',self.provider,None,'',Contacts(self.root/'contacts.sqlite3'),True)
        self.assertEqual(response.action,'draft')
    def test_attachment_words_recovered_when_model_omits_query(self):
        plan=json.dumps({'action':'draft','query':''})
        response=run('Напиши buyer@example.invalid и приложи счёт на бумагу','',lambda *args:plan,'local','test',self.provider,None,'',Contacts(self.root/'contacts.sqlite3'))
        self.assertEqual(response.action,'draft');self.assertIn('бумагу',response.attachment_candidates[0])
    def test_simple_overview_does_not_depend_on_model(self):
        response=run('Покажи последние письма, ничего не меняй.','',lambda *args:(_ for _ in ()).throw(AssertionError()),'local','test',self.provider,None,'',Contacts(self.root/'contacts.sqlite3'))
        self.assertIn('supplier@example.invalid',response.text)

if __name__=='__main__': unittest.main()

"""Contract tests with synthetic objects. No live Exchange or sending."""
import io
import json
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock,patch
from dataclasses import replace
from exchange_provider import ExchangeProvider,ExchangeSettings,plain_body
from mail_provider import changed_categories,eligible,storage_key,PROCESSED,RULE_VERSION
from demo_exchange import DemoExchangeProvider
from mail_service import sort_mail

class ExchangeContractTests(unittest.TestCase):
    def settings(self,**kwargs):
        return ExchangeSettings('https://mail.example.invalid/EWS/Exchange.asmx','test@example.invalid','DOMAIN\\test',**kwargs)
    def item(self,**kwargs):
        values=dict(id='opaque/ID+=',parent_folder_id=NS(id='inbox'),is_draft=False,
            categories=['User/Keep','Agent/Личное'],attachments=[],subject='Проверка',sender=NS(email_address='a@example.invalid'),
            datetime_received='2026-11-05',text_body='Текст',body='Текст',mime_content=None)
        values.update(kwargs)
        return NS(**values)
    def provider(self,item=None,**kwargs):
        account=Mock();account.inbox.id='inbox'
        account.inbox.all.return_value.only.return_value.get.return_value=item or self.item()
        return ExchangeProvider(account,self.settings(**kwargs))
    def test_endpoint_validation(self):
        self.settings().validate()
        for url in ['http://mail/EWS/Exchange.asmx','https://user:secret@mail/EWS/Exchange.asmx',
                    'https://mail/owa','https://mail/EWS/Exchange.asmx?password=x']:
            with self.subTest(url=url),self.assertRaises(ValueError): replace(self.settings(),endpoint=url).validate()
    def test_connect_uses_explicit_endpoint_ntlm_without_autodiscover(self):
        import exchangelib
        with patch('exchangelib.Account') as account,patch('exchangelib.Configuration') as config,patch('exchangelib.Credentials') as credentials:
            account.return_value.inbox.all.return_value.only.return_value.__getitem__.return_value=[]
            ExchangeProvider.connect(self.settings(),'secret-test')
            self.assertFalse(account.call_args.kwargs['autodiscover'])
            self.assertEqual(config.call_args.kwargs['service_endpoint'],self.settings().endpoint)
            self.assertEqual(config.call_args.kwargs['auth_type'],exchangelib.NTLM)
            self.assertTrue(credentials.called)
    def test_read_does_not_mark_read_or_mutate(self):
        item=self.item();p=self.provider(item)
        mail=p.get(item.id)
        self.assertEqual(mail.text,'Текст');self.assertEqual(mail.sender,'a@example.invalid')
        self.assertFalse(hasattr(item,'is_read'))
    def test_mail_moved_outside_scope_is_rejected(self):
        p=self.provider(self.item(parent_folder_id=NS(id='sent')))
        with self.assertRaisesRegex(ValueError,'входящих'): p.get('id')
    def test_classification_preserves_user_categories(self):
        item=self.item();item.save=Mock();p=self.provider(item,readonly=False)
        p.classify(item.id,'Работа')
        self.assertIn('User/Keep',item.categories);self.assertIn('Agent/Работа',item.categories)
        self.assertNotIn('Agent/Личное',item.categories)
        item.save.assert_called_once_with(update_fields=['categories'])
    def test_readonly_and_send_permissions(self):
        p=self.provider()
        with self.assertRaises(PermissionError): p.classify('id','Работа')
        with self.assertRaises(PermissionError): p.send('a@example.invalid','Тема','Текст',[])
        p=self.provider(readonly=False,allow_send=False)
        with self.assertRaises(PermissionError): p.send('a@example.invalid','Тема','Текст',[])
    def test_snapshot_selection_before_changes(self):
        p=self.provider()
        p.account.inbox.all.return_value.only.return_value.order_by.return_value=[
            self.item(id='a',categories=[]),self.item(id='a',categories=[]),
            self.item(id='b',categories=[PROCESSED]),self.item(id='c',is_draft=True),self.item(id='d',categories=[])]
        self.assertEqual(p.collect(1,False,False,threading.Event(),Mock()),['a'])
        self.assertEqual(p.collect(1,False,True,threading.Event(),Mock()),['a','d'])
    def test_reprocess_and_invalid_category(self):
        self.assertTrue(eligible([PROCESSED],True));self.assertFalse(eligible([RULE_VERSION],True))
        with self.assertRaises(ValueError): changed_categories([],'invented')
    def test_html_and_mime_body(self):
        self.assertEqual(plain_body(self.item(text_body=None,body='<p>Привет</p><script>bad()</script>')).strip(),'Привет')
        from email.message import EmailMessage
        message=EmailMessage();message.set_content('Тело письма')
        self.assertIn('Тело письма',plain_body(self.item(mime_content=message.as_bytes())))
    def test_attachment_download_is_bounded(self):
        from exchangelib import FileAttachment
        file=FileAttachment(name='report.txt',size=5)
        from exchangelib.attachments import AttachmentId
        file.attachment_id=AttachmentId(id='attachment')
        item=self.item(attachments=[file]);p=self.provider(item)
        with patch.object(FileAttachment,'fp',new_callable=__import__('unittest').mock.PropertyMock,return_value=io.BytesIO(b'hello')):
            self.assertEqual(p.download(item.id,'attachment'),b'hello')
        file.size=21*1024*1024
        with self.assertRaises(ValueError): p.download(item.id,'attachment')
    def test_send_success_and_unknown_outcome_not_retried(self):
        p=self.provider(readonly=False,allow_send=True)
        with patch('exchangelib.Message') as message:
            self.assertEqual(p.send('a@example.invalid','Тема','Текст',[('report.txt',b'data')]),'sent')
            message.return_value.send_and_save.assert_called_once()
            message.return_value.send_and_save.side_effect=TimeoutError('uncertain')
            with self.assertRaisesRegex(RuntimeError,'не подтверждён'): p.send('a@example.invalid','Тема','Текст',[])
            self.assertEqual(message.return_value.send_and_save.call_count,2)  # one call per user action
    def test_styles_exact_recipient_only(self):
        p=self.provider()
        p.account.sent.all.return_value.only.return_value.order_by.return_value=[
            self.item(text_body='Чужое письмо',to_recipients=[NS(email_address='other@example.invalid')]),
            self.item(text_body='Отчёт готов',to_recipients=[NS(email_address='a@example.invalid')])]
        self.assertEqual(p.style_samples('a@example.invalid'),['Отчёт готов'])

class OfflineExchangeTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.provider=DemoExchangeProvider(self.root/'demo')
        self.settings=dict(limit='10',endpoint='unused',model='unused',folder=str(self.root/'files'))
    def run_sort(self,answer='Работа'):
        sort_mail(self.provider,self.settings,lambda *args:answer,'system',threading.Event(),Mock(),Mock(),all_mail=True)
    def test_sort_attachment_metadata_and_idempotency(self):
        self.run_sort()
        self.assertEqual(self.provider.collect(10,False,True,threading.Event(),Mock()),[])
        self.assertEqual(len(list((self.root/'files').rglob('*.txt'))),1)
        from catalog import Catalog
        catalog=Catalog(self.root/'files');catalog.scan();row=catalog.search('4200')[0]
        self.assertTrue(row['message_id'].startswith('demo-exchange:'))
        self.assertEqual(row['name'],'Счёт на бумагу.txt')
        self.assertEqual(DemoExchangeProvider(self.root/'demo').state,self.provider.state)
    def test_invalid_answer_does_not_mark_or_save(self):
        self.run_sort('Wrong')
        self.assertEqual(self.provider.state,{})
        self.assertFalse((self.root/'files').exists())
    def test_quarantine_does_not_download(self):
        with patch.object(self.provider,'download',side_effect=AssertionError('must not download')):
            self.run_sort('Карантин')
    def test_readonly_preview_leaves_categories_unchanged(self):
        self.provider.readonly=True;self.run_sort();self.assertEqual(self.provider.state,{})
    def test_stopped_collection_no_changes(self):
        stop=threading.Event();stop.set()
        sort_mail(self.provider,self.settings,Mock(),'',stop,Mock(),Mock(),all_mail=True)
        self.assertEqual(self.provider.state,{})
    def test_same_remote_id_different_mailboxes_isolated(self):
        a=storage_key(self.provider,'same');self.provider.mailbox='other@example.invalid'
        self.assertNotEqual(a,storage_key(self.provider,'same'))
    def test_demo_send_only_writes_eml(self):
        path=Path(self.provider.send('a@example.invalid','Тема','Текст',[('report.txt',b'data')]))
        self.assertTrue(path.is_file());self.assertEqual(path.parent,self.root/'demo'/'outbox')
    def test_settings_do_not_persist_password(self):
        from connection_settings import save,load
        path=self.root/'settings.json';save(path,{'password':'NEVER_SAVE','username':'domain\\user'})
        self.assertNotIn('NEVER_SAVE',path.read_text());self.assertNotIn('password',load(path))
        self.assertTrue(load(path)['readonly']);self.assertFalse(load(path)['allow_send'])

if __name__=='__main__': unittest.main()

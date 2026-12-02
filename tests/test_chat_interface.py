"""End-to-end Tk and offline model stub; only synthetic mail, no network sends."""
import json
import tempfile
import tkinter as tk
import unittest
from pathlib import Path
from unittest.mock import patch
from app import App

def plan(action,sender='',query='',question=''):
    return json.dumps(dict(action=action,sender=sender,query=query,question=question),ensure_ascii=False)

class ChatInterfaceTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.private_patch=patch('app.PRIVATE',self.root);self.private_patch.start();self.addCleanup(self.private_patch.stop)
        self.window=tk.Tk();self.app=App(self.window);self.window.update()
        self.addCleanup(self.app.close)
        self.app.connect({'connection':{'provider':'demo-exchange'}});self.app.pump_ui()
        self.app.folder.set(str(self.root/'attachments'))
    def submit(self,text,responses):
        self.app.chat_input.insert('1.0',text)
        with patch('app.ask_model',side_effect=responses),patch('app.threading.Thread') as worker:
            self.app.chat_submit()
            worker.call_args.kwargs['target']()
            self.app.pump_ui()
    def contents(self): return self.app.chat_output.get('1.0','end')
    def test_homepage_count_through_chat(self):
        self.assertTrue(self.app.pages['Чат'].winfo_ismapped())
        self.submit('Сколько раз писал supplier@example.invalid?',[plan('count','supplier@example.invalid')])
        self.assertIn('Найдено писем: 1',self.contents())
        self.assertIn('Счёт за поставку бумаги',self.contents())
    def test_find_sender_and_attachment_in_chat(self):
        self.submit('Кто прислал счёт на бумагу?',[plan('find',query='счёт бумагу')])
        self.assertIn('supplier@example.invalid',self.contents())
        self.assertNotIn('Счёт на бумагу.txt',self.contents())
        self.submit('Что приложено?',[])
        self.assertIn('Счёт на бумагу.txt',self.contents())
    def test_followup_uses_previous_verified_mail(self):
        self.submit('Кто прислал счёт на бумагу?',[plan('find',query='счёт бумагу')])
        self.assertIsNotNone(self.app.chat_last_result)
        self.submit('А когда он его прислал?',[])
        self.assertIn('По найденному письму',self.contents());self.assertIn('2026-11-01',self.contents())
    def test_find_select_newer_and_compare_previous_mail_attachments(self):
        from mail_provider import Mail,Attachment
        provider=self.app.mail_provider
        provider.messages={
            'old':Mail('old','a@example.invalid','Смета первый вариант','Смета','2024-03-02',attachments=[Attachment('a','смета.txt',10)]),
            'new':Mail('new','a@example.invalid','Смета второй вариант','Смета','2024-04-03',attachments=[Attachment('b','смета.txt',10)]),
        }
        provider.download=lambda mid,aid: {'old':'Сумма: 100','new':'Сумма: 200'}[mid].encode('utf-8')
        self.submit('Найди письма про смету',[plan('find',query='смета')])
        self.assertIsNotNone(self.app.chat_last_result,self.contents())
        self.assertEqual(len(self.app.chat_last_result['messages']),2)
        self.submit('первое',[])
        self.submit('а более свежее?',[])
        self.assertEqual(self.app.chat_last_result['selected_id'],'new')
        self.submit('чем отличается от первого?',[])
        self.assertIn('Сумма: 100',self.contents());self.assertIn('Сумма: 200',self.contents())
        self.assertIn('дата получения не доказывает порядок версий',self.contents())
        self.assertFalse((self.root/'exchange-demo'/'outbox').exists())
    def test_model_failure_does_not_poison_next_request(self):
        self.submit('Сколько писем от supplier@example.invalid?',[RuntimeError('сервер не отвечает')])
        self.assertEqual(self.app.chat_pending,'')
        self.submit('Сколько писем от supplier@example.invalid?',[plan('count','supplier@example.invalid')])
        self.assertIn('Найдено писем: 1',self.contents())
        self.assertNotIn('Уточнение:',self.app.chat_pending)
    def test_document_question_and_context_from_chat(self):
        folder=self.root/'attachments';folder.mkdir(exist_ok=True)
        document=folder/'test.txt';document.write_text('Сумма к оплате: 7500 рублей.',encoding='utf-8')
        self.app.chat_selected_files=[str(document)]
        answer=json.dumps({'answer':'Сумма 7500 рублей','quote':'Сумма к оплате: 7500 рублей.'},ensure_ascii=False)
        self.submit('Какая сумма в документе?',[answer])
        self.assertIn('Цитата',self.contents());self.assertIn('7500',self.contents())
        self.assertEqual(self.app.chat_last_result['type'],'document')
        self.submit('а там какая сумма?',[answer]);self.assertIn('7500',self.contents())
        self.app.chat_clear_files();self.assertFalse(self.app.chat_selected_files);self.assertTrue(document.exists())
    def test_chat_compares_two_files_without_sending_them(self):
        folder=self.root/'attachments';folder.mkdir(exist_ok=True)
        old=folder/'old.txt';new=folder/'new.txt'
        old.write_text('Сумма: 7500',encoding='utf-8');new.write_text('Сумма: 9500',encoding='utf-8')
        self.app.chat_selected_files=[str(old),str(new)]
        self.submit('Сравни эти документы',[])
        self.assertIn('7500',self.contents());self.assertIn('9500',self.contents())
        self.submit('А сумма?',[]);self.assertIn('О каком документе речь',self.contents())
        answer=json.dumps({'answer':'9500','quote':'Сумма: 9500'},ensure_ascii=False)
        self.submit('А какая сумма во втором?', [answer])
        self.assertIn('Цитата: «Сумма: 9500»',self.contents())
        self.assertFalse((self.root/'exchange-demo'/'outbox').exists())
        self.app.chat_new_dialog();self.assertFalse(self.app.chat_selected_files);self.assertTrue(old.exists())
    def test_document_request_without_file_asks_for_one(self):
        self.submit('Какая сумма в документе?',[])
        self.assertIn('Сначала выберите',self.contents())
    def test_compare_one_selected_file_with_exact_named_mail_attachment(self):
        folder=self.root/'attachments';folder.mkdir(exist_ok=True)
        document=folder/'new.txt';document.write_text('Счёт на оплату бумаги\nСумма: 9500 рублей',encoding='utf-8')
        self.app.chat_selected_files=[str(document)]
        self.submit('Сравни с вложением из почты с названием «Счёт на бумагу.txt»',[])
        self.assertIn('4200',self.contents());self.assertIn('9500',self.contents())
        self.assertIn('supplier@example.invalid',self.contents())
        self.assertFalse((self.root/'exchange-demo'/'outbox').exists())
    def test_switching_mailbox_clears_previous_result(self):
        self.app.chat_last_result={'source':('gmail','old@example.invalid'),'messages':[]}
        self.app.connect({'connection':{'provider':'demo-exchange'}});self.app.pump_ui()
        self.assertIsNone(self.app.chat_last_result)
    def test_generate_draft_and_attach_exact_source_without_send(self):
        generated=json.dumps({'recipient':'buyer@example.invalid','subject':'Бумага',
            'body':'Направляю документы по бумаге.','attachment_queries':[]},ensure_ascii=False)
        self.submit('Напиши buyer@example.invalid и приложи счёт на бумагу',
            [plan('draft',query='счёт бумагу'),generated])
        self.assertIn('Черновик',self.contents());self.assertIn('Счёт на бумагу.txt',self.contents())
        self.assertEqual(len(self.app.files),1)
        self.assertFalse((self.root/'exchange-demo'/'outbox').exists())
        with patch('app.messagebox.askyesno',return_value=False): self.app.send()
        self.assertFalse((self.root/'exchange-demo'/'outbox').exists())
    def test_ambiguous_file_prompt_keeps_request(self):
        self.submit('Напиши buyer@example.invalid и приложи файл',[plan('draft')])
        self.assertIn('Какой файл',self.contents());self.assertTrue(self.app.chat_pending)
    def test_draft_prepared_for_another_account_cannot_be_sent(self):
        self.app.draft_source=('exchange','old@example.invalid')
        with patch('app.messagebox.showerror') as error,patch('app.messagebox.askyesno') as confirm:
            self.app.send()
        error.assert_called_once();confirm.assert_not_called()
    def test_add_picture_and_ask_what_it_shows(self):
        from PIL import Image
        picture=self.root/'picture.png';Image.new('RGB',(20,20),'red').save(picture)
        with patch('app.filedialog.askopenfilenames',return_value=[str(picture)]):
            self.app.chat_import_file()
        self.assertTrue(Path(self.app.chat_selected_image).exists())
        with patch('chat_images.analyze_image',return_value='Красный квадрат'):
            self.submit('Что на картинке?',[])
        self.assertIn('Красный квадрат',self.contents())
        self.assertEqual(self.app.chat_image_context,'Красный квадрат')
    def test_connect_automatically_builds_catalog(self):
        folder=self.root/'auto'
        self.app.connect({'connection':{'provider':'demo-exchange'},'folder':str(folder)})
        from catalog import Catalog
        self.assertTrue(Catalog(folder).search('бумаг'))
        self.assertEqual(self.app.mail_provider.state,{})
    def test_chat_handles_model_emoji_on_windows_tk(self):
        self.app.chat_append('Помощник','Поиск 🔍 завершён')
        self.assertIn('Поиск',self.contents())
        self.assertIn('завершён',self.contents())
    def test_fetch_model_list_and_select_only_text_model(self):
        from io import BytesIO
        payload=json.dumps({'data':[{'id':'model-9b'},{'id':'text-embedding-test'}]}).encode()
        response=BytesIO(payload)
        with patch('app.urllib.request.build_opener') as opener:
            opener.return_value.open.return_value=response
            self.app.refresh_models({'endpoint':'http://127.0.0.1:22227/v1'});self.app.pump_ui()
        self.assertEqual(self.app.model.get(),'model-9b')
        self.assertEqual(tuple(self.app.model_choices['values']),('model-9b',))
    def test_fetch_selects_single_loaded_model_from_multiple(self):
        from io import BytesIO
        listing=json.dumps({'data':[{'id':'model-4b'},{'id':'model-9b'}]}).encode()
        detailed=json.dumps({'models':[{'type':'llm','loaded_instances':[{'id':'model-9b'}]}]}).encode()
        with patch('app.urllib.request.build_opener') as opener:
            opener.return_value.open.side_effect=[BytesIO(listing),BytesIO(detailed)]
            self.app.refresh_models({'endpoint':'http://127.0.0.1:22227/v1'});self.app.pump_ui()
        self.assertEqual(self.app.model.get(),'model-9b')

if __name__=='__main__': unittest.main()

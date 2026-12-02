"""Tk integration against offline mailbox only; no corporate network."""
import tempfile
import tkinter as tk
import unittest
from pathlib import Path
from unittest.mock import patch,Mock
from app import App

class ExchangeInterfaceTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.patch=patch('app.PRIVATE',Path(self.temp.name));self.patch.start();self.addCleanup(self.patch.stop)
        self.window=tk.Tk();self.app=App(self.window);self.window.update()
        self.addCleanup(self.app.close)
    def connect_demo(self):
        self.app.connect({'connection':{'provider':'demo-exchange'}})
        self.app.pump_ui()
    def test_demo_connection_and_password_not_persisted(self):
        self.app.mail_password.set('DO_NOT_SAVE')
        self.connect_demo()
        self.assertEqual(self.app.mail_provider.kind,'demo-exchange')
        self.assertIsNone(self.app.gmail)
        self.assertEqual(self.app.mail_password.get(),'')
        self.assertNotIn('DO_NOT_SAVE',(Path(self.temp.name)/'mail-connection.json').read_text())
    def test_demo_sort_and_send_with_confirmation(self):
        self.connect_demo()
        settings=dict(limit='5',endpoint='unused',model='unused',folder=str(Path(self.temp.name)/'files'))
        with patch('app.ask_model',return_value='Работа'):
            self.app.sort(settings)
        self.assertEqual(len(self.app.mail_provider.state),3)
        self.app.recipient.set('test@example.invalid');self.app.subject.set('Тест')
        self.app.body.insert('1.0','Проверяем локальную отправку')
        self.app.folder.set(settings['folder'])
        def immediate(action): action(settings)
        with patch('app.messagebox.askyesno',return_value=True),patch.object(self.app,'run',side_effect=immediate):
            self.app.send()
        self.assertEqual(len(list((Path(self.temp.name)/'exchange-demo'/'outbox').glob('*.eml'))),1)
    def test_sending_blocked_before_confirmation(self):
        self.connect_demo();self.app.mail_provider.readonly=True
        with patch('app.messagebox.showerror') as error,patch('app.messagebox.askyesno') as confirm:
            self.app.send()
        error.assert_called_once();confirm.assert_not_called()
    def test_failed_exchange_connection_hides_auth_error_details(self):
        self.connect_demo()
        connection=dict(provider='exchange',ews_url='https://mail.example.invalid/EWS/Exchange.asmx',
            mailbox='a@example.invalid',username='DOMAIN\\a',password='SECRET_NOT_FOR_LOG',
            readonly=True,allow_send=False,ca_bundle='')
        with patch('exchange_provider.ExchangeProvider.connect',side_effect=OSError('SECRET_NOT_FOR_LOG')):
            with self.assertRaises(RuntimeError) as result: self.app.connect({'connection':connection})
        self.assertNotIn('SECRET_NOT_FOR_LOG',str(result.exception))
        self.assertIsNone(self.app.mail_provider)

if __name__=='__main__': unittest.main()

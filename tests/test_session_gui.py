import json, os, tempfile, tkinter as tk, unittest
from pathlib import Path
from unittest.mock import patch, Mock
from app import App

class TestSessionGUI(unittest.TestCase):
 def test_default_records_visible_conversation_and_survives_close(self):
  with tempfile.TemporaryDirectory() as d, patch('app.PRIVATE',Path(d)), patch.dict(os.environ):
   os.environ.pop('MAIL_AGENT_TEST_JOURNAL',None)
   window=tk.Tk();window.withdraw();app=App(window)
   try:
    app.chat_append('Вы','Привет')
    app.chat_append('Помощник','Здравствуйте')
    journal=app.test_journal
    rows=[json.loads(line) for line in journal.events.read_text(encoding='utf-8').splitlines()]
    self.assertEqual([(r['role'],r['text']) for r in rows[-2:]],[('Вы','Привет'),('Помощник','Здравствуйте')])
    self.assertEqual(journal.folder.parent,Path(d)/'chat_sessions')
   finally: app.close()
   self.assertIn('Здравствуйте',journal.view.read_text(encoding='utf-8'))
   self.assertIn('Привет',journal.view.read_text(encoding='utf-8'))
 def test_explicit_disabled_mode_does_not_create_journal(self):
  with tempfile.TemporaryDirectory() as d, patch('app.PRIVATE',Path(d)), patch.dict('os.environ',{'MAIL_AGENT_TEST_JOURNAL':'0'}):
   window=tk.Tk();window.withdraw();app=App(window)
   try:
    app.chat_append('Вы','Привет');self.assertIsNone(app.test_journal)
    self.assertFalse((Path(d)/'chat_sessions').exists())
   finally: app.close()
 def test_new_dialog_preserves_earlier_messages_in_session_log(self):
  with tempfile.TemporaryDirectory() as d, patch('app.PRIVATE',Path(d)), patch.dict('os.environ',{'MAIL_AGENT_TEST_JOURNAL':'1'}):
   window=tk.Tk();window.withdraw();app=App(window)
   try:
    app.chat_append('Вы','Первый разговор')
    app.chat_new_dialog()
    app.chat_append('Вы','Второй разговор')
    content=app.test_journal.view.read_text(encoding='utf-8')
    self.assertIn('Первый разговор',content)
    self.assertIn('Новый разговор',content)
    self.assertIn('Второй разговор',content)
   finally: app.close()
 def test_failed_initialization_reports_that_recording_is_off(self):
  with tempfile.TemporaryDirectory() as d, patch('app.PRIVATE',Path(d)), patch.dict('os.environ',{'MAIL_AGENT_TEST_JOURNAL':'1'}), patch('session_journal.SessionJournal',side_effect=OSError('disk error')), patch('app.messagebox.showerror') as error:
   window=tk.Tk();window.withdraw();app=App(window)
   try:
    self.assertIsNone(app.test_journal)
    self.assertTrue(app.test_journal_error)
    error.assert_called_once()
    self.assertIn('не записывается',error.call_args.args[1])
   finally: app.close()
 def test_failed_write_is_visible_and_recording_stops(self):
  with tempfile.TemporaryDirectory() as d, patch('app.PRIVATE',Path(d)), patch.dict('os.environ',{'MAIL_AGENT_TEST_JOURNAL':'0'}), patch('app.messagebox.showerror') as error:
   window=tk.Tk();window.withdraw();app=App(window)
   try:
    app.test_journal=Mock();app.test_journal.append.side_effect=OSError('disk error')
    app.chat_append('Вы','Проверь письмо')
    self.assertIsNone(app.test_journal);error.assert_called_once()
    self.assertIn('Проверь письмо',app.chat_output.get('1.0','end'))
   finally: app.close()

if __name__=='__main__':unittest.main()

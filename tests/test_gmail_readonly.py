import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock,patch
from app import App

class GmailReadOnlyTests(unittest.TestCase):
    def test_sort_stops_before_any_api_changes(self):
        app=App.__new__(App);app.mail_provider=None;app.gmail=Mock();app.gmail_readonly=True
        with self.assertRaises(PermissionError):app.sort({'limit':'5'})
        app.gmail.users.assert_not_called()
    def test_send_blocked_before_confirmation(self):
        app=App.__new__(App);app.mail_provider=None;app.gmail=Mock();app.gmail_readonly=True
        with patch('app.messagebox.showerror') as error,patch('app.messagebox.askyesno') as confirm:
            app.send()
        error.assert_called_once();confirm.assert_not_called();app.gmail.users.assert_not_called()
    def test_connect_readonly_no_initial_attachment_index(self):
        app=App.__new__(App);app.gmail=None;app.mail_provider=None;app.post=Mock();app.log=Mock();app.index_after_connect=Mock();app.prepare_gmail_index=Mock()
        gmail=Mock();gmail.users.return_value.getProfile.return_value.execute.return_value={'emailAddress':'test@example.invalid'}
        with patch('app.connect_gmail',return_value=gmail) as connect:
            app.connect({'connection':{'provider':'gmail','readonly':True},'folder':'unused'})
        connect.assert_called_once_with(readonly=True)
        app.index_after_connect.assert_not_called();app.prepare_gmail_index.assert_called_once();self.assertTrue(app.gmail_readonly)
    def test_prepare_gmail_index_reports_progress_and_incomplete_scope(self):
        from chat_search import Scan
        app=App.__new__(App);app.gmail=Mock();app.connected_mailbox='test@example.invalid'
        app.stop_sorting=threading.Event();app.log=Mock()
        adapter=Mock()
        def fake_scan(stop,progress):
            progress(25)
            return Scan(messages=[],complete=False,warnings=['предел'])
        adapter.scan.side_effect=fake_scan
        with patch('chat_agent.search_adapter',return_value=adapter):app.prepare_gmail_index()
        logs='\n'.join(str(call.args[0]) for call in app.log.call_args_list)
        self.assertIn('Просмотрено писем: 25',logs);self.assertIn('не полностью',logs)
        self.assertFalse(app._chat_echo_logs)

if __name__=='__main__':unittest.main()

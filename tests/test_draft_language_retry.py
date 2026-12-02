import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from app import App
from contacts import Contacts


def answer(recipient, subject, body):
    return json.dumps({'recipient': recipient, 'subject': subject, 'body': body,
                       'attachment_queries': []}, ensure_ascii=False)


class DraftLanguageRetryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.app = App.__new__(App)
        self.app.contacts = Contacts(Path(self.temp.name) / 'contacts.sqlite3')
        self.app.gmail = None
        self.app.window = Mock()
        self.app.window.after.side_effect = lambda delay, callback: callback()
        self.app.recipient, self.app.subject, self.app.body = Mock(), Mock(), Mock()
        self.app.attachments, self.app.log = Mock(), Mock()
        self.app.generated_recipient = Mock()
        self.settings = {'prompt': 'Write to buyer@example.invalid that the meeting is postponed.',
                         'recipient': '', 'files': [], 'use_style': False,
                         'endpoint': 'unused', 'model': 'unused'}

    def test_retries_once_and_keeps_recipient_and_content_validation(self):
        outputs = [answer('buyer@example.invalid', 'Встреча', 'Встреча перенесена.'),
                   answer('buyer@example.invalid', 'Meeting', 'The meeting is postponed.')]
        with patch('app.ask_model', side_effect=outputs) as model:
            self.app.draft(self.settings)
        self.assertEqual(model.call_count, 2)
        self.assertIn('English only', model.call_args_list[0].args[2])
        self.app.generated_recipient.assert_called_once_with('buyer@example.invalid')
        self.app.body.insert.assert_called_once_with('1.0', 'Hello!\n\nThe meeting is postponed.')

    def test_second_wrong_language_is_rejected(self):
        output = answer('buyer@example.invalid', 'Встреча', 'Встреча перенесена.')
        with patch('app.ask_model', return_value=output) as model:
            with self.assertRaisesRegex(ValueError, 'Язык черновика'):
                self.app.draft(self.settings)
        self.assertEqual(model.call_count, 2)
        self.app.body.insert.assert_not_called()

    def test_retry_cannot_change_recipient(self):
        outputs = [answer('buyer@example.invalid', 'Встреча', 'Встреча перенесена.'),
                   answer('other@example.invalid', 'Meeting', 'The meeting is postponed.')]
        with patch('app.ask_model', side_effect=outputs):
            self.app.draft(self.settings)
        # The explicitly resolved recipient takes precedence over model output.
        self.app.generated_recipient.assert_called_once_with('buyer@example.invalid')

    def test_correct_first_response_does_not_retry(self):
        output = answer('buyer@example.invalid', 'Meeting', 'The meeting is postponed.')
        with patch('app.ask_model', return_value=output) as model:
            self.app.draft(self.settings)
        self.assertEqual(model.call_count, 1)


if __name__ == '__main__':
    unittest.main()

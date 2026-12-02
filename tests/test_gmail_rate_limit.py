import json
import unittest
from threading import Event
from unittest.mock import MagicMock, Mock, patch

from googleapiclient.errors import HttpError
from httplib2 import Response
from chat_search import GmailSearch, GmailScanStopped, gmail_read


def http_error(status, reason='rateLimitExceeded'):
    body={'error':{'code':status,'message':'quota','errors':[{'reason':reason}]}}
    return HttpError(Response({'status':str(status)}),json.dumps(body).encode())


class GmailRateLimitTests(unittest.TestCase):
    @patch('chat_search.random.uniform',return_value=0)
    @patch('chat_search.time.sleep')
    def test_quota_errors_retry_then_return_original_result(self,sleep,_random):
        for status,reason in [(403,'rateLimitExceeded'),(403,'userRateLimitExceeded'),(429,'anything')]:
            with self.subTest(status=status,reason=reason):
                sleep.reset_mock()
                request=Mock();request.execute.side_effect=[http_error(status,reason),{'messages':[]}]
                self.assertEqual(gmail_read(request),{'messages':[]})
                self.assertEqual(request.execute.call_count,2)
                sleep.assert_called_once_with(1)

    @patch('chat_search.time.sleep')
    def test_other_errors_never_retry(self,sleep):
        for status,reason in [(403,'insufficientPermissions'),(403,'forbidden'),(401,'authError'),(400,'badRequest'),(500,'backendError')]:
            with self.subTest(status=status,reason=reason):
                request=Mock();request.execute.side_effect=http_error(status,reason)
                with self.assertRaises(HttpError):gmail_read(request)
                self.assertEqual(request.execute.call_count,1)
        sleep.assert_not_called()

    @patch('chat_search.time.sleep')
    def test_malformed_403_is_not_assumed_to_be_rate_limit(self,sleep):
        request=Mock();request.execute.side_effect=HttpError(Response({'status':'403'}),b'not-json')
        with self.assertRaises(HttpError):gmail_read(request)
        sleep.assert_not_called()

    @patch('chat_search.random.uniform',return_value=0)
    @patch('chat_search.time.sleep')
    def test_bounded_exponential_backoff_and_clear_error(self,sleep,_random):
        request=Mock();request.execute.side_effect=http_error(403)
        with self.assertRaisesRegex(RuntimeError,'Gmail.*ограничил'):
            gmail_read(request,max_retries=7)
        self.assertEqual(request.execute.call_count,8)
        self.assertEqual([x.args[0] for x in sleep.call_args_list],[1,2,4,8,16,32,60])

    def test_stopped_before_request(self):
        stop=Event();stop.set();request=Mock()
        with self.assertRaises(GmailScanStopped):gmail_read(request,stop)
        request.execute.assert_not_called()

    def test_stop_interrupts_quota_wait(self):
        stop=Mock();stop.is_set.return_value=False;stop.wait.return_value=True
        request=Mock();request.execute.side_effect=http_error(403)
        with self.assertRaises(GmailScanStopped):gmail_read(request,stop)
        self.assertEqual(request.execute.call_count,1)
        stop.wait.assert_called_once()

    @patch('chat_search.time.sleep')
    def test_scan_retries_message_and_keeps_scope_complete(self,_sleep):
        gmail=MagicMock();api=gmail.users.return_value.messages.return_value
        api.list.return_value.execute.return_value={'messages':[{'id':'one'}]}
        message={'id':'one','internalDate':'1767225600000','labelIds':['INBOX'],
                 'payload':{'headers':[{'name':'From','value':'a@example.invalid'}]}}
        api.get.return_value.execute.side_effect=[http_error(403),message]
        scan=GmailSearch(gmail,'u@example.invalid').scan()
        self.assertTrue(scan.complete)
        self.assertEqual([m.id for m in scan.messages],['one'])

    @patch('chat_search.time.sleep')
    def test_scan_retries_page(self,_sleep):
        gmail=MagicMock();api=gmail.users.return_value.messages.return_value
        api.list.return_value.execute.side_effect=[http_error(403),{'messages':[]}]
        self.assertTrue(GmailSearch(gmail,'u@example.invalid').scan().complete)

    def test_stopped_during_scan_returns_partial_not_complete(self):
        gmail=MagicMock();api=gmail.users.return_value.messages.return_value
        api.list.return_value.execute.side_effect=http_error(403)
        stop=Mock();stop.is_set.return_value=False;stop.wait.return_value=True
        scan=GmailSearch(gmail,'u@example.invalid').scan(stop=stop)
        self.assertFalse(scan.complete)
        self.assertIn('остановлено',scan.warnings[0])

    @patch('chat_search.time.sleep')
    def test_download_retries_and_returns_bytes(self,_sleep):
        gmail=MagicMock();api=gmail.users.return_value.messages.return_value
        api.attachments.return_value.get.return_value.execute.side_effect=[http_error(403),{'data':'aGVsbG8='}]
        self.assertEqual(GmailSearch(gmail,'u@example.invalid').download('one','attachment'),b'hello')

if __name__=='__main__': unittest.main()

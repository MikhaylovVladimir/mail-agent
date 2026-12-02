import base64
import unittest
from unittest.mock import Mock
from outlook_graph import OutlookGraphProvider

class OutlookGraphTests(unittest.TestCase):
    def setUp(self):
        self.provider=OutlookGraphProvider('fake-test-token');self.provider.mailbox='test@example.invalid'
    def test_all_folders_excludes_deleted_and_junk_and_their_children(self):
        def get(path):
            if '/deleteditems?' in path:return {'id':'deleted'}
            if '/junkemail?' in path:return {'id':'junk'}
            raise AssertionError(path)
        def pages(path):
            if path.startswith('/v1.0/me/mailFolders?$'):
                return iter([{'id':'in','displayName':'Inbox','childFolderCount':1},{'id':'deleted','displayName':'Deleted','childFolderCount':1},{'id':'junk','displayName':'Junk','childFolderCount':0}])
            if '/in/childFolders?' in path:return iter([{'id':'sub','displayName':'Projects','childFolderCount':0}])
            if '/deleted/childFolders?' in path:return iter([{'id':'secret','displayName':'Deleted sub','childFolderCount':0}])
            if '/messages?' in path:
                fid='sub' if '/sub/' in path else 'in'
                return iter([{'id':'mail-'+fid,'parentFolderId':fid,'from':{'emailAddress':{'address':'a@example.invalid'}},'subject':'Hello','body':{'content':'text'},'receivedDateTime':'2026-01-02T00:00:00Z'}])
            raise AssertionError(path)
        self.provider._get=Mock(side_effect=get);self.provider._pages=Mock(side_effect=pages)
        result=self.provider.scan()
        self.assertEqual({m.id for m in result.messages},{'mail-in','mail-sub'})
        self.assertEqual(self.provider._allowed,{'in','sub'})
        self.assertFalse(any('/secret/messages' in c.args[0] or '/junk/messages' in c.args[0] for c in self.provider._pages.call_args_list))
        self.assertTrue(result.complete)
    def test_download_rechecks_message_folder(self):
        self.provider._allowed={'safe'};self.provider._get=Mock(return_value={'parentFolderId':'deleted'})
        with self.assertRaises(ValueError):self.provider.download('m','a')
    def test_download_file_content(self):
        self.provider._allowed={'safe'};self.provider._get=Mock(side_effect=[{'parentFolderId':'safe'},
            {'@odata.type':'#microsoft.graph.fileAttachment','size':3,'contentBytes':base64.b64encode(b'abc').decode()}])
        self.assertEqual(self.provider.download('m','a'),b'abc')
    def test_pagination_rejects_untrusted_host_before_token_send(self):
        self.provider._session.get=Mock()
        with self.assertRaises(ValueError):self.provider._get('https://evil.example/path')
        self.provider._session.get.assert_not_called()
    def test_no_write_or_send(self):
        with self.assertRaises(PermissionError):self.provider.send('x','y','z',[])
        with self.assertRaises(PermissionError):self.provider.classify('m','x')

if __name__=='__main__':unittest.main()

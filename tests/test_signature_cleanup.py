"""Old signature files are marked locally, never deleted."""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from catalog import Catalog
from mail_provider import Attachment, Mail, storage_key
from chat_search import Scan
from signature_cleanup import candidates, apply


class CleanupTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.provider=SimpleNamespace(kind='exchange',mailbox='a@example.invalid')
        image=Attachment('inline-id','image001.png',3,signature_decoration=True)
        self.mail=Mail('msg','a@example.invalid','subject','body',attachments=[image])
        self.scan=Scan([self.mail],True,[],'test')
        self.folder=self.root/storage_key(self.provider,'msg');self.folder.mkdir(parents=True)
        self.name=hashlib.sha256(b'inline-id').hexdigest()[:16]+'_image001.png'
        self.file=self.folder/self.name;self.file.write_bytes(b'png')
        meta={'provider':'exchange','mailbox':'a@example.invalid','remote_id':'msg','filename':'image001.png'}
        (self.folder/'.source.json').write_text(json.dumps({self.name:meta}),encoding='utf-8')

    def test_mark_hides_in_catalog_without_deleting(self):
        matches=candidates(self.root,self.provider,self.scan)
        self.assertEqual(len(matches),1)
        self.assertEqual(apply(self.root,matches),1)
        self.assertTrue(self.file.exists())
        self.assertTrue((self.folder/'.source.before-signature.json').exists())
        self.assertFalse(Catalog(self.root).search())
        self.assertFalse(candidates(self.root,self.provider,self.scan))

    def test_other_mailbox_or_unclassified_image_is_not_marked(self):
        self.provider.mailbox='other@example.invalid'
        self.assertFalse(candidates(self.root,self.provider,self.scan))
        self.provider.mailbox='a@example.invalid'
        self.mail.attachments=[Attachment('inline-id','image001.png',3)]
        self.assertFalse(candidates(self.root,self.provider,self.scan))

    def test_changed_metadata_is_not_overwritten(self):
        matches=candidates(self.root,self.provider,self.scan)
        (self.folder/'.source.json').write_text('{}',encoding='utf-8')
        with self.assertRaisesRegex(ValueError,'изменились'):apply(self.root,matches)
        self.assertTrue(self.file.exists())


if __name__=='__main__':unittest.main()

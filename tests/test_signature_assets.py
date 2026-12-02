"""Synthetic EWS signatures: conservative, no real mail or deletion."""
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock

from mail_provider import Attachment, Mail
from chat_agent import citation
from chat_search import Scan, find_content
from mail_index import initial_index
from signature_assets import exchange_attachments


class FakeFile:
    def __init__(self, name='image001.png', is_inline=True, content_id='pic-1',
                 content_type='image/png', size=4096, attachment_id='file-1'):
        self.name=name;self.is_inline=is_inline;self.content_id=content_id
        self.content_type=content_type;self.size=size;self.attachment_id=NS(id=attachment_id)


def parse(part, body='<p>С уважением,</p><img src="cid:pic-1">'):
    return exchange_attachments(NS(body=body,attachments=[part]), FakeFile)[0]


class SignatureClassificationTests(unittest.TestCase):
    def test_decorative_signature_images_are_classified_with_corrobating_metadata(self):
        for name in ['image001.png','image002.jpg','image12.gif','logo.png','logo-company.png',
                     'LOGO.JPG','icon_vk.png','social-vk.png','логотип.png','иконка.png']:
            with self.subTest(name=name):
                part=FakeFile(name=name)
                self.assertTrue(parse(part).signature_decoration)

    def test_signoffs_and_content_ids_are_normalized(self):
        for signoff in ['С уважением','С\u00a0уважением','Best regards','Kind regards','С наилучшими пожеланиями']:
            with self.subTest(signoff=signoff):
                self.assertTrue(parse(FakeFile(content_id='<Pic-1>'),f'<p>{signoff},</p><img src="cid:PIC-1">').signature_decoration)

    def test_uncertain_and_business_files_are_never_hidden(self):
        cases=[
            (FakeFile(is_inline=False),'<p>С уважением</p><img src="cid:pic-1">'),
            (FakeFile(is_inline=None),'<p>С уважением</p><img src="cid:pic-1">'),
            (FakeFile(content_id=''),'<p>С уважением</p><img src="cid:pic-1">'),
            (FakeFile(content_id='other'),'<p>С уважением</p><img src="cid:pic-1">'),
            (FakeFile(content_type='application/pdf'),'<p>С уважением</p><img src="cid:pic-1">'),
            (FakeFile(name='схема_объекта.png'),'<p>С уважением</p><img src="cid:pic-1">'),
            (FakeFile(name='счёт.pdf',content_type='application/pdf'),'<p>С уважением</p><img src="cid:pic-1">'),
            (FakeFile(size=0),'<p>С уважением</p><img src="cid:pic-1">'),
            (FakeFile(size=129*1024),'<p>С уважением</p><img src="cid:pic-1">'),
            (FakeFile(),'<p>Схема объекта:</p><img src="cid:pic-1">'),
            (FakeFile(),'<img src="cid:pic-1"><p>С уважением</p>'),
            (FakeFile(),'<p>С уважением</p><img src="https://example.invalid/logo.png">'),
            (FakeFile(),'<p>С уважением</p><a href="cid:pic-1">файл</a>'),
            (FakeFile(),''),
            (FakeFile(name='image001.pdf',content_type='application/pdf'),'<p>С уважением</p><img src="cid:pic-1">'),
            (FakeFile(name='screenshot.png'),'<p>С уважением</p><img src="cid:pic-1">'),
        ]
        for part,body in cases:
            with self.subTest(name=part.name,body=body,inline=part.is_inline):
                self.assertFalse(parse(part,body).signature_decoration)

    def test_citation_does_not_present_decoration_as_ordinary_attachment(self):
        mail=Mail('1','sender@example.invalid','Тема','Текст',attachments=[
            Attachment('logo','image001.png',10,signature_decoration=True),
            Attachment('doc','договор.pdf',100)])
        result=citation(mail)
        self.assertIn('договор.pdf',result)
        self.assertNotIn('image001.png',result)
        self.assertIn('картинок подписи отдельно: 1',result)

    def test_normal_search_does_not_download_known_signature_but_explicit_logo_query_can(self):
        mail=Mail('1','sender@example.invalid','Тема','Текст',attachments=[
            Attachment('logo','logo.png',10,signature_decoration=True)])
        adapter=Mock();scan=Scan([mail],True,[],'test')
        find_content(adapter,scan,'договор')
        adapter.download.assert_not_called()
        hits,_=find_content(adapter,scan,'логотип')
        self.assertFalse(hits)  # English filename is not a literal Russian match.
        adapter.download.assert_called_once()

    def test_initial_index_skips_known_signature_and_preserves_unknown_picture(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);adapter=Mock(kind='exchange',mailbox='test@example.invalid')
            mail=Mail('1','sender@example.invalid','Тема','Текст',attachments=[
                Attachment('logo','image001.png',10,signature_decoration=True),
                Attachment('photo','фото.png',10)])
            adapter.scan.return_value=Scan([mail],True,[],'test')
            adapter.download.return_value=b'image-data'
            initial_index(adapter,root/'files',root/'private',threading.Event(),Mock())
            adapter.download.assert_called_once_with('1','photo')
            self.assertEqual(len(list((root/'files').rglob('*.png'))),1)


if __name__=='__main__':unittest.main()

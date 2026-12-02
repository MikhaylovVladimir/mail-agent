import io,tempfile,unittest
from pathlib import Path
from PIL import Image
from demo_exchange import DemoExchangeProvider
from mail_provider import Mail,Attachment
from chat_search import DemoSearch,find_content,OCR_PAGE_LIMIT
from chat_draft import find_draft_attachment

class SearchOCRTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.provider=DemoExchangeProvider(self.root/'demo')
        buffer=io.BytesIO();Image.new('RGB',(20,20),'white').save(buffer,format='PNG');self.data=buffer.getvalue()
        self.provider.messages={'m':Mail('m','test@example.invalid','Документы','', '2026-01-01',attachments=[Attachment('a','scan.png',len(self.data))])}
        self.provider.download=lambda *args:self.data
    def test_twenty_terms_found_in_ocr_text(self):
        terms=['договор','накладная','оплата','поставка','сотрудник','склад','бумага','закупка','оборудование','расходы',
               'встреча','контракт','отчет','реквизиты','условия','подпись','согласование','документы','командировка','организация']
        for term in terms:
            with self.subTest(term=term):
                adapter=DemoSearch(self.provider);hits,notes=find_content(adapter,adapter.scan(),term,lambda image:'Сведения: '+term)
                self.assertEqual(len(hits),1);self.assertEqual(hits[0][2][0][0].name,'scan.png');self.assertEqual(notes,[])
    def test_draft_can_select_image_found_via_ocr(self):
        adapter=DemoSearch(self.provider)
        path,source,notes=find_draft_attachment(adapter,'договор',self.root/'files',lambda image:'подписанный договор')
        self.assertTrue(Path(path).is_file());self.assertIn('scan.png',source)
    def test_ocr_text_is_available_to_semantic_search_with_limit(self):
        adapter=DemoSearch(self.provider);contents={'m':''}
        hits,notes=find_content(adapter,adapter.scan(),'совсем другое',lambda image:'Договор на оборудование '+('х'*2000),contents)
        self.assertFalse(hits)
        self.assertIn('Договор на оборудование',contents['m'])
        self.assertIn('scan.png',contents['m'])
        self.assertLessEqual(len(contents['m']),1200)
    def test_only_selected_messages_have_attachment_text_retained(self):
        adapter=DemoSearch(self.provider);contents={'other':''}
        find_content(adapter,adapter.scan(),'другое',lambda image:'Конфиденциальная строка',contents)
        self.assertNotIn('m',contents)
    def test_missing_ocr_is_reported(self):
        adapter=DemoSearch(self.provider);hits,notes=find_content(adapter,adapter.scan(),'договор')
        self.assertFalse(hits);self.assertTrue(notes)
    def test_budget_reports_incomplete(self):
        for n in range(5):
            self.provider.messages[str(n)]=Mail(str(n),'test@example.invalid','Документы','','2026-01-01',attachments=[Attachment(str(n),f'{n}.png',len(self.data))])
        adapter=DemoSearch(self.provider);calls=[]
        hits,notes=find_content(adapter,adapter.scan(),'договор',lambda image:(calls.append(1) or 'договор'))
        self.assertEqual(len(calls),OCR_PAGE_LIMIT);self.assertTrue(any('лимит OCR' in item for item in notes))

if __name__=='__main__':unittest.main()

"""Grounding, partial coverage and document comparison contract tests."""
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import Mock
from xml.sax.saxutils import escape

from openpyxl import Workbook
from catalog import extract_text,MAX_TEXT
from document_chat import (Document,answer_document,compare_documents,document_intent,
                           load_documents,mail_filename,wants_compare)
from tests.test_documents import text_pdf


def write_docx(path,paragraphs):
    xml='<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'+''.join('<w:p><w:r><w:t>'+escape(p)+'</w:t></w:r></w:p>' for p in paragraphs)+'</w:body></w:document>'
    with zipfile.ZipFile(path,'w') as archive:archive.writestr('word/document.xml',xml)


class DocumentChatTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name)
        self.doc=Document('счет.txt','Сумма к оплате: 7500 рублей.\nСрок оплаты: 15 марта.','Текст извлечён')

    def test_twenty_natural_document_phrases_are_recognised(self):
        questions=['что написано в документе','какая сумма в счете','о чём файл',
            'кратко по документу','проанализируй договор','прочитай файл',
            'что указано в договоре','какой срок в документе','содержание документа',
            'какая сумма в pdf','сравни файлы','сравните два договора',
            'в чем разница между файлами','чем отличаются документы','что изменилось в договоре',
            'что написано в таблице','о чем отчет','что содержится в файле',
            'кратко о docx','прочитай xlsx']
        for question in questions:
            with self.subTest(question=question):self.assertTrue(document_intent(question))

    def test_mutating_or_draft_request_not_hijacked(self):
        for question in ['напиши письмо и приложи файл','отправь документ','удали документ','подготовь черновик с договором']:
            with self.subTest(question=question):self.assertFalse(document_intent(question,{'type':'document'}))

    def test_followup_needs_explicit_document_context(self):
        self.assertTrue(document_intent('а там какая сумма?',{'type':'document'}))
        self.assertFalse(document_intent('а там какая сумма?',None))

    def test_local_text_and_docx_and_pdf_are_extracted(self):
        (self.root/'one.txt').write_text('Договор и сумма 7500',encoding='utf-8')
        write_docx(self.root/'two.docx',['Поставка бумаги','Срок: 17.12.2026'])
        text_pdf(self.root/'three.pdf')
        docs=load_documents(self.root,[self.root/'one.txt',self.root/'two.docx',self.root/'three.pdf'])
        self.assertIn('7500',docs[0].text);self.assertIn('17.12.2026',docs[1].text);self.assertIn('September',docs[2].text)

    def test_excel_cells_and_formula_are_read_without_evaluation(self):
        workbook=Workbook();sheet=workbook.active;sheet.title='Счёт'
        sheet['A1']='Итого';sheet['B1']=7500;sheet['B2']='=B1*2';workbook.save(self.root/'invoice.xlsx')
        text,status=extract_text(self.root/'invoice.xlsx')
        for expected in ['Счёт','A1: Итого','B1: 7500','B2: =B1*2']:self.assertIn(expected,text)
        self.assertIn('не пересчитываются',status)

    def test_unreadable_or_outside_file_does_not_invent_answer(self):
        with self.assertRaises(ValueError):load_documents(self.root,[self.root.parent/'outside.txt'])
        (self.root/'unknown.bin').write_bytes(b'abc')
        doc=load_documents(self.root,[self.root/'unknown.bin'])[0]
        answer=answer_document(doc,'Какая сумма?',Mock(),'local','test')
        self.assertIn('нельзя',answer);self.assertNotIn('7500',answer)

    def test_truncation_is_marked_not_full_read(self):
        path=self.root/'large.txt';path.write_text('a'*(MAX_TEXT+20),encoding='utf-8')
        text,status=extract_text(path)
        self.assertEqual(len(text),MAX_TEXT);self.assertIn('Частично',status)

    def test_model_quote_must_be_verbatim_and_numbers_grounded(self):
        bad=[{'answer':'Сумма 8000','quote':'Сумма к оплате: 7500 рублей.'},
             {'answer':'Сумма 7500','quote':'Сумма: 7500'},
             {'answer':'7500','quote':''}, {'answer':'','quote':'Сумма к оплате: 7500 рублей.'},
             {'answer':'Сумма 7500','quote':'нет в документе'}]
        for value in bad:
            with self.subTest(value=value):
                reply=answer_document(self.doc,'Сколько?',Mock(return_value=json.dumps(value,ensure_ascii=False)),'local','test')
                self.assertIn('Не удалось подтвердить',reply)

    def test_model_response_with_valid_quote_is_cautious_not_certified(self):
        model=Mock(return_value=json.dumps({'answer':'Сумма 7500 рублей','quote':'Сумма к оплате: 7500 рублей.'},ensure_ascii=False))
        reply=answer_document(self.doc,'Какая сумма?',model,'local','test')
        self.assertIn('7500',reply);self.assertIn('Цитата',reply);self.assertIn('может ошибиться',reply)

    def test_model_failure_or_injection_is_not_success(self):
        for value in ['not json','{"answer":"Отправил письмо", "quote":"Фальшивая цитата"}', '{}']:
            with self.subTest(value=value):
                self.assertIn('Не удалось подтвердить',answer_document(self.doc,'что там?',Mock(return_value=value),'local','test'))

    def test_genuine_quote_does_not_prove_payment_or_name_of_payer(self):
        cases=[
            ('Сведения об оплате отсутствуют.','Счёт оплачен?', 'Нет, не оплачен.'),
            ('Информация о поставке не указана.','Доставлен ли товар?', 'Нет, не доставлен.'),
            ('Оплата еще не поступила.','Кто оплатил?', 'Оплата еще не поступила.'),
        ]
        for text,question,answer in cases:
            with self.subTest(question=question):
                data=json.dumps({'answer':answer,'quote':text},ensure_ascii=False)
                reply=answer_document(Document('a.txt',text,'Текст извлечён'),question,Mock(return_value=data),'local','test')
                self.assertIn('Не удалось подтвердить',reply)

    def test_comparison_reports_both_versions_and_never_hides_changed_sum(self):
        left=Document('old.txt','Цена: 7500\nСрок: май','Текст извлечён')
        right=Document('new.txt','Цена: 9500\nСрок: июнь','Текст извлечён')
        reply=compare_documents(left,right)
        for item in ['old.txt','new.txt','7500','9500','май','июнь','оформление']:self.assertIn(item,reply)
        self.assertNotIn('совпадают',reply)

    def test_identical_incomplete_text_never_claims_full_equality(self):
        result=compare_documents(Document('a','одинаково','Частично прочитано'),Document('b','одинаково','Текст извлечён'))
        self.assertIn('сравниваемые фрагменты совпадают',result);self.assertIn('не относится ко всему',result)

    def test_inaccessible_file_cannot_be_compared(self):
        result=compare_documents(self.doc,Document('broken.pdf','','PDF защищён'))
        self.assertIn('не выполнено',result);self.assertNotIn('совпадают',result)

    def test_large_comparison_discloses_limit(self):
        result=compare_documents(Document('a','x'*90000,'ok'),Document('b','x'*80000+'y','ok'))
        self.assertIn('не относится ко всему',result)

    def test_mail_comparison_requires_explicit_quoted_name(self):
        self.assertEqual(mail_filename('сравни с вложением из почты с названием «договор.docx»'),'договор.docx')
        for question in ['сравни с письмом от Ивана','сравни с документом','сравни с почтой договор.docx']:
            with self.subTest(question=question):self.assertFalse(mail_filename(question))


if __name__=='__main__':unittest.main()

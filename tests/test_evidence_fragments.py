import unittest
from unittest.mock import Mock,patch
from chat_search import matching_excerpt,find_content,Scan
from mail_provider import Mail,Attachment

class EvidenceTests(unittest.TestCase):
    def test_varied_words_are_shown_as_source_fragments(self):
        pairs=[('счет','Прошу оплатить счет на бумагу.'),('бумага','Доставили бумага А4.'),('договор','Подписан договор поставки.'),('встреча','Перенесена встреча команды.'),('оборудование','Приняли оборудование вчера.'),('поставка','Ожидается поставка завтра.'),('отчет','Отчет готов.'),('накладная','Прилагаю накладная.'),('заказ','Новый заказ поступил.'),('оплата','Ожидается оплата.'),('принтер','Сломался принтер.'),('ремонт','Завершен ремонт.'),('картридж','Нужен картридж.'),('отпуск','Оформлен отпуск.'),('склад','Закрыт склад.'),('контракт','Получен контракт.'),('проект','Утвержден проект.'),('реестр','Изменен реестр.'),('семинар','Завтра семинар.'),('инженер','Приглашен инженер.')]
        for query,text in pairs:
            with self.subTest(query=query):self.assertIn(query,matching_excerpt(query,text).casefold().replace('ё','е'))
    def test_no_matching_text_returns_no_fragment(self):
        self.assertEqual(matching_excerpt('договор','Счёт оплачен'), '')
    def test_late_match_is_not_replaced_by_start_of_letter(self):
        excerpt=matching_excerpt('договор',('начало '*300)+'договор подписан')
        self.assertIn('договор подписан',excerpt);self.assertLessEqual(len(excerpt),242)
    def test_attachment_evidence_keeps_file_name_and_actual_content(self):
        mail=Mail('1','a@example.invalid','Сопроводительное','',attachments=[Attachment('a','данные.txt',10)])
        evidence={}
        adapter=Mock();adapter.download.return_value='Договор на поставку подписан'.encode()
        hits,_=find_content(adapter,Scan(messages=[mail]),'договор',evidence=evidence)
        self.assertEqual(len(hits),1)
        self.assertIn('данные.txt',evidence['1'][0][0]);self.assertIn('Договор',evidence['1'][0][1])
    def test_name_only_does_not_claim_attachment_content(self):
        mail=Mail('1','a@example.invalid','Письмо','',attachments=[Attachment('a','договор.txt',10)])
        adapter=Mock();adapter.download.return_value='ничего подходящего'.encode();evidence={}
        hits,_=find_content(adapter,Scan(messages=[mail]),'договор',evidence=evidence)
        self.assertTrue(hits);self.assertEqual(evidence,{})

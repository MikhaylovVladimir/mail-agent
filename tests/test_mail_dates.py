import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
from mail_dates import period,message_day,ambiguous_document_month,mask_literal_subjects
from chat_agent import run
from contacts import Contacts
from demo_exchange import DemoExchangeProvider
from mail_provider import Mail

def plan(action='count',sender='supplier@example.invalid',query=''):
    return json.dumps({'action':action,'sender':sender,'query':query,'question':''})

class DateTests(unittest.TestCase):
    def test_twenty_quoted_titles_do_not_become_date_filters(self):
        titles=['Budget 2026','Report 2025','Invoice Q4 2024','Отчёт за март 2023','Проект за ноябрь 2022',
                'План на 2021 год','Договор 2020','Счёт 2019','Архив 2018','Отчёт 2017']
        for title in titles:
            for quote in ('«{}»','"{}"'):
                question='Найди письмо с темой '+quote.format(title)
                with self.subTest(question=question):self.assertIsNone(period(mask_literal_subjects(question)))
    def test_period_outside_title_is_still_applied(self):
        question='Найди письмо с темой «Отчёт за март 2023» за 2025 год'
        selected=period(mask_literal_subjects(question))
        self.assertEqual(selected[:2],(date(2025,1,1),date(2025,12,31)))
    def test_year_in_unquoted_request_is_not_silently_ignored(self):
        with self.assertRaises(ValueError):period(mask_literal_subjects('Найди счёт 2025'))
    def test_search_quoted_title_does_not_filter_received_year(self):
        self.provider.messages['title']=Mail('title','sender@example.invalid','Budget 2026','Budget details','2025-01-02')
        r=self.ask('Найди письмо с темой «Budget 2026»',plan('find',query='Budget 2026'))
        self.assertIn('sender@example.invalid',r.text)
        self.assertNotIn('дата получения 01.01.2026',r.text)
    def test_twenty_workplace_document_period_phrasings_are_ambiguous(self):
        documents=['отчёт','счёт','договор','акт','накладную','документ','ведомость','отчеты','счета','договоры']
        months=['сентябрь 2026','март 2025']
        for document in documents:
            for month in months:
                text=f'Найди {document} за {month}'
                with self.subTest(text=text):self.assertTrue(ambiguous_document_month(text,period(text)))
    def test_explicit_received_period_not_treated_as_ambiguous(self):
        text='Найди отчёт, полученный в сентябре 2026'
        self.assertFalse(ambiguous_document_month(text,period(text)))
    def test_document_period_requires_clarification(self):
        r=self.ask('Кто прислал отчёт за сентябрь 2026?',plan('find',query='отчёт'))
        self.assertIn('дате получения',r.text);self.assertIn('содержимом',r.text);self.assertTrue(r.pending)
    def test_user_can_clarify_period_in_document(self):
        first=self.ask('Кто прислал счёт за ноябрь 2026?',plan('find',query='счёт'))
        follow=run('по содержанию',first.pending,lambda *args:plan('find',query='счёт'),'local','test',self.provider,None,'',self.contacts)
        self.assertIn('период ищется в содержимом',follow.text)
        self.assertNotIn('дата получения 01.11.2026',follow.text)
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        root=Path(self.temp.name);self.provider=DemoExchangeProvider(root/'demo');self.contacts=Contacts(root/'contacts.db')
        self.provider.messages['old']=Mail('old','supplier@example.invalid','Старое','Бумага','2025-01-02')
    def ask(self,question,response=None):
        return run(question,'',lambda *args:response or plan(),'local','test',self.provider,None,'',self.contacts)
    def test_year_filters_and_explains_scope(self):
        r=self.ask('Сколько писем от supplier@example.invalid за 2026 год?')
        self.assertIn('Найдено писем: 1',r.text);self.assertNotIn('Старое',r.text);self.assertIn('время Москвы',r.text)
    def test_year_2025(self):
        self.assertIn('Старое',self.ask('Сколько писем от supplier@example.invalid за 2025 год?').text)
    def test_month(self):
        self.assertEqual(period('за ноябрь 2026')[:2],(date(2026,11,1),date(2026,11,30)))
    def test_interval(self):
        self.assertEqual(period('с 01.02.2024 по 29.02.2024')[:2],(date(2024,2,1),date(2024,2,29)))
    def test_single_date(self):
        self.assertEqual(period('за 01.11.2026')[:2],(date(2026,11,1),date(2026,11,1)))
    def test_date_offset_converts_to_moscow(self):
        self.assertEqual(message_day('2025-12-31T22:00:00Z'),date(2026,1,1))
        self.assertEqual(message_day('Wed, 31 Dec 2025 22:00:00 +0000'),date(2026,1,1))
    def test_relative_date_asks(self):
        r=self.ask('Сколько писем от supplier@example.invalid за прошлый год?')
        self.assertIn('Укажите',r.text);self.assertNotIn('Найдено писем: 2',r.text)
    def test_multiple_years_asks(self):
        self.assertIn('несколько периодов',self.ask('Сколько писем от supplier@example.invalid за 2025 и 2026?').text)
    def test_unsupported_bare_year_range_does_not_ignore_dates(self):
        r=self.ask('Сколько писем от supplier@example.invalid с 2025 по 2026?')
        self.assertIn('Укажите',r.text);self.assertNotIn('Найдено писем:',r.text)
    def test_unknown_date_never_claims_exact(self):
        self.provider.messages['unknown']=Mail('unknown','supplier@example.invalid','Неизвестно','', 'not a date')
        r=self.ask('Сколько писем от supplier@example.invalid за 2026 год?')
        self.assertIn('не менее',r.text);self.assertIn('дата неизвестна',r.text)
    def test_find_ignores_period_words(self):
        r=self.ask('Кто прислал счёт на бумагу за 2026 год?',plan('find',query='счёт бумагу 2026'))
        self.assertIn('supplier@example.invalid',r.text);self.assertNotIn('Старое',r.text)
    def test_invalid_date_rejected(self):
        with self.assertRaises(ValueError): period('с 31.02.2026 по 01.03.2026')
    def test_period_sort_must_not_touch_all_mail(self):
        r=self.ask('Разбери письма за 2026 год',plan('sort'))
        self.assertNotEqual(r.action,'sort');self.assertIn('не поддерживается',r.text)
    def test_everyday_period_sort_is_never_silently_routed_to_overview(self):
        verbs=['Разбери','Разберите','Отсортируй','Отсортируйте','Сортируй','Сортируйте','Классифицируй','Классифицируйте','Категоризируй','Категоризируйте']
        periods=['за 2026 год','за январь 2025']
        for verb in verbs:
            for value in periods:
                with self.subTest(verb=verb,period=value):
                    r=run(f'{verb} письма {value}','',lambda *args:(_ for _ in ()).throw(AssertionError('модель не нужна')),'local','test',self.provider,None,'',self.contacts)
                    self.assertIn('не поддерживается',r.text);self.assertNotEqual(r.action,'sort')

if __name__=='__main__':unittest.main()

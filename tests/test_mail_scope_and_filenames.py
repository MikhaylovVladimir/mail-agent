import json
import unittest
from datetime import date
from unittest.mock import patch

import chat_agent
from mail_dates import mask_literal_subjects, period


class FilenameDateTests(unittest.TestCase):
    def test_quoted_filenames_are_not_received_date(self):
        cases = [
            'Найди письмо с вложением «акт 01.11.2026.pdf».',
            'Кто прислал файл «счёт 2026.docx» и когда?',
            'Найди документ «план на ноябрь 2026.pdf».',
            'Покажи вложение «за 2026 год.xlsx».',
            'Найди файл "2026-11-01 report.pdf".',
            'Найди файл с названием «сегодня.pdf».',
            'Ищу файл по имени «за ноябрь 2026.xlsx».',
            'Найди письмо с файлом «07.11.2026.pdf».',
            'Найди письмо с вложением "отчёт 2026.pdf".',
            'Найди документа «план 2026.docx».',
            'Что в документе «план на 2026 год.docx»?',
            'Найди письма с темой «Отчёт за 2026 год».',
            'Найди письмо по теме "сегодня".',
            'Найди вложения «отчёт вчера.pdf».',
            'Найди файл под названием «октябрь 2026.pdf».',
            'Что с файлом «прошлый месяц.docx»?',
        ]
        for value in cases:
            with self.subTest(value=value):
                self.assertIsNone(period(mask_literal_subjects(value), today=date(2026,12,2)))

    def test_external_date_is_still_applied(self):
        for value in ('Найди файл «за ноябрь 2026.pdf» за ноябрь 2026',
                      'Найди вложение «2026.pdf» за ноябрь 2026',
                      'Кто прислал файл "за ноябрь 2026.xlsx" за ноябрь 2026?'):
            with self.subTest(value=value):
                selected=period(mask_literal_subjects(value), today=date(2026,12,2))
                self.assertEqual(selected[:2],(date(2026,11,1),date(2026,11,30)))
                literal=value[value.index('«')+1:value.index('»')] if '«' in value else value[value.index('"')+1:value.rindex('"')]
                self.assertIn(literal,chat_agent.without_period(value))
                self.assertIsNone(period(mask_literal_subjects(chat_agent.without_period(value))))

    def test_two_external_periods_remain_an_error(self):
        query='Найди файл «отчёт 2026.pdf» за ноябрь 2026 за октябрь 2026'
        with self.assertRaises(ValueError):period(mask_literal_subjects(query))

    def test_unrelated_quotes_are_not_hidden(self):
        self.assertEqual(period(mask_literal_subjects('Найди «вчера»'),today=date(2026,12,2))[:2],(date(2026,12,1),date(2026,12,1)))


class MailChatScopeTests(unittest.TestCase):
    def test_capability_questions_do_not_invent_general_assistant_capabilities(self):
        cases = ['Чем ты можешь помочь?', 'Привет! Я не хочу разбираться в почте. Чем ты можешь помочь?',
                 'Чем можешь помочь?', 'Чем ты можешь мне помочь?', 'Расскажи, чем ты можешь помочь!',
                 'Что ты умеешь?', 'Твои возможности?', 'Что можешь?', 'Что ты можешь?',
                 'А чем можешь мне помочь?']
        def unexpected(*args, **kwargs):raise AssertionError('Для подсказки возможностей модель не нужна')
        for question in cases:
            with self.subTest(question=question):
                reply=chat_agent.run(question,'',unexpected,'','',None,None,'',None)
                self.assertIn('письм',reply.text.casefold())
                self.assertNotIn('книг',reply.text.casefold())
                self.assertTrue(reply.chat_turn)

    def test_chat_prompt_is_mail_scoped_and_includes_history(self):
        seen=[]
        def ask(endpoint,model,system,prompt):
            seen.append((system,json.loads(prompt)))
            return 'Можно поискать по теме или словам из письма.'
        history=[{'role':'user','text':'Помоги с почтой'}, {'role':'assistant','text':'Помогу найти письмо.'}]
        plan={'action':'chat','sender':'','query':'','question':''}
        with patch.object(chat_agent,'request_plan',return_value=plan):
            reply=chat_agent.run('А если не помню, кто написал?', '', ask, '', '', None,None,'',None, history=history)
        self.assertTrue(reply.chat_turn)
        self.assertIn('только в рамках работы с почтой',seen[0][0])
        self.assertIn('вне работы с почтой',seen[0][0])
        self.assertEqual(seen[0][1]['предыдущие_реплики'],history)

if __name__ == '__main__': unittest.main()

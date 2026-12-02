"""Conversation safety: date selection is limited to prior visible results."""
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from chat_agent import run
from mail_provider import Mail


class PreviousVersionTests(unittest.TestCase):
    def setUp(self):
        self.provider=SimpleNamespace(kind='exchange',mailbox='user@example.invalid')
        self.old=Mail('old','a@example.invalid','Первый договор','Сумма 100','2024-03-02')
        self.middle=Mail('middle','a@example.invalid','Второй договор','Сумма 200','2024-04-03')
        self.new=Mail('new','a@example.invalid','Третий договор','Сумма 300','2024-05-04')
        self.context={'source':('exchange','user@example.invalid'),'messages':[self.old,self.middle,self.new]}
        self.ask=Mock(side_effect=AssertionError('Model should not choose from prior results'))

    def call(self,question,context=None,provider=None):
        return run(question,'',self.ask,'local','test',provider or self.provider,None,'',Mock(),context=self.context if context is None else context)

    def test_twenty_everyday_latest_phrasings_use_only_results(self):
        questions=['самое новое','а самое новое?', 'покажи самое новое письмо','и самый новый',
            'самый свежий','самая свежая','покажи самую свежую версию','более свежий',
            'а более свежее?', 'покажи более новую версию','а есть более свежий?',
            'позднее','самое позднее','последнее письмо','последний вариант',
            'а поновее?', 'и свежее','покажи новую версию','новый вариант','найди самое свежее']
        for question in questions:
            with self.subTest(question=question):
                reply=self.call(question)
                self.assertIn('Третий договор',reply.text);self.assertNotIn('Первый договор',reply.text)
                self.assertIn('предыдущих результатов',reply.text);self.assertIn('Новый поиск не выполнялся',reply.text)
                self.assertIn('не доказывает версию',reply.text)

    def test_older_selection(self):
        for question in ['самое старое','покажи раннее письмо','самый старый','а более старое?']:
            with self.subTest(question=question):
                reply=self.call(question);self.assertIn('Первый договор',reply.text)

    def test_select_number_then_more_recent_and_go_back_to_list(self):
        selected=self.call('первое')
        self.assertEqual(selected.context['selected_id'],'old')
        newer=self.call('а более свежее?',selected.context)
        self.assertEqual(newer.context['selected_id'],'new')
        middle=self.call('второе',newer.context)
        self.assertEqual(middle.context['selected_id'],'middle')
        self.assertIn('Второй договор',middle.text)

    def test_no_newer_result_does_not_claim_new_search(self):
        selected=self.call('третье');reply=self.call('а более свежее?',selected.context)
        self.assertIn('нет письма',reply.text);self.assertIn('Новый поиск не выполнялся',reply.text)

    def test_single_previous_result_does_not_claim_other_version(self):
        self.context['messages']=[self.old]
        reply=self.call('а более свежее?')
        self.assertIn('только одно письмо',reply.text);self.assertNotIn('Самое позднее',reply.text)

    def test_same_day_or_unknown_date_requires_clarification(self):
        for date in ['2024-05-04','неизвестно','2024-05-04T12:30:00']:
            with self.subTest(date=date):
                self.context['messages']=[self.new,Mail('other','a@example.invalid','Другой','',date)]
                reply=self.call('самое новое')
                self.assertIn('Выберите',reply.text);self.assertNotIn('Самое позднее',reply.text)

    def test_semantic_suggestions_keep_uncertainty(self):
        self.context['match_type']='semantic';reply=self.call('самое новое')
        self.assertIn('возможное совпадение',reply.text);self.assertIn('проверьте',reply.text)

    def test_other_mailbox_or_missing_context_cannot_leak_prior_results(self):
        other=SimpleNamespace(kind='exchange',mailbox='other@example.invalid')
        reply=self.call('самое новое',provider=other)
        self.assertIn('Сначала найдите',reply.text);self.assertNotIn('Третий договор',reply.text)
        reply=run('самое новое','',self.ask,'local','test',None,None,'',Mock(),context=None)
        self.assertIn('Сначала найдите',reply.text)

    def test_only_first_ten_results_are_considered(self):
        self.context['messages']=[Mail(str(i),'a@example.invalid',f'Письмо {i}','','2024-01-01') for i in range(10)]
        self.context['messages'].append(Mail('hidden','a@example.invalid','Не показано','','2025-01-01'))
        reply=self.call('самое новое')
        self.assertNotIn('Не показано',reply.text);self.assertIn('одинаковую дату',reply.text)

    def test_mutating_request_never_becomes_selection(self):
        ask=Mock(return_value='{"action":"unavailable"}')
        reply=run('удали самое новое письмо','',ask,'local','test',self.provider,None,'',Mock(),context=self.context)
        self.assertNotIn('Самое позднее',reply.text);self.assertEqual(reply.action,'answer')


if __name__=='__main__':unittest.main()

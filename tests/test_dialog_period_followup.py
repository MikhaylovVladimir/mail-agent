"""Realistic multi-turn date follow-ups on a synthetic mailbox."""
import json
import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest.mock import Mock

from chat_agent import run
from contacts import Contacts
from demo_exchange import DemoExchangeProvider
from mail_dates import MOSCOW, period
from mail_provider import Mail


def plan(action='count',sender='supplier@example.invalid',query=''):
    return json.dumps({'action':action,'sender':sender,'query':query,'question':''})


class DialogueDates(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        root=Path(self.tmp.name)
        self.provider=DemoExchangeProvider(root/'demo');self.contacts=Contacts(root/'contacts.db')
        self.today=datetime.now(MOSCOW).date()
        previous=self.today.replace(day=1)-timedelta(days=1)
        self.provider.messages={
            'current':Mail('current','supplier@example.invalid','Текущий','',self.today.isoformat()),
            'previous':Mail('previous','supplier@example.invalid','Прошлый','',previous.isoformat()),
        }
        self.ask=Mock(return_value=plan())

    def call(self,question,pending='',context=None,ask=None,provider=None):
        return run(question,pending,ask or self.ask,'local','test',provider or self.provider,None,'',self.contacts,context=context)

    def test_relative_months_and_day_intervals(self):
        today=date(2026,1,12)
        cases={
            'в этом месяце':(date(2026,1,1),today),
            'за текущий месяц':(date(2026,1,1),today),
            'в прошлом месяце':(date(2025,12,1),date(2025,12,31)),
            'за прошлый месяц':(date(2025,12,1),date(2025,12,31)),
            'в предыдущем месяце':(date(2025,12,1),date(2025,12,31)),
            'за предыдущий месяц':(date(2025,12,1),date(2025,12,31)),
            'за последние 2 недели':(date(2025,12,30),today),
            'последние 7 дней':(date(2026,1,6),today),
            'сегодня':(today,today), 'вчера':(date(2026,1,11),date(2026,1,11)),
            'позавчера':(date(2026,1,10),date(2026,1,10)),
            'с 07 ноября 2025 года':(date(2025,11,7),today),
            'с 7го ноября 2025 года':(date(2025,11,7),today),
            'с седьмого ноября 2025 года':(date(2025,11,7),today),
        }
        for question,expected in cases.items():
            with self.subTest(question=question):self.assertEqual(period(question,today)[:2],expected)

    def test_ambiguous_week_request_never_guesses(self):
        with self.assertRaises(ValueError):period('какие письма приходили 2 недели назад?',self.today)

    def test_future_start_and_invalid_dates_rejected(self):
        for question in ['с 99 ноября 2025 года','с 7 ноября 2099 года','за последние 0 дней','за последние 999 недель']:
            with self.subTest(question=question),self.assertRaises(ValueError):period(question,date(2026,1,12))

    def test_date_clarification_does_not_accumulate_bad_answers(self):
        ask=Mock(return_value=plan('overview'))
        first=self.call('какие сообщения приходили 2 недели назад?',ask=ask)
        self.assertTrue(first.pending);self.assertIn('период',first.text)
        second=self.call('с 7го ноября',pending=first.pending,ask=ask)
        self.assertEqual(first.pending,second.pending)
        self.assertNotIn('несколько периодов',second.text)
        third=self.call('за ноябрь 2025',pending=second.pending,ask=ask)
        self.assertFalse(third.pending);self.assertIn('01.11.2025',third.text)
        self.assertNotIn('несколько периодов',third.text)

    def test_new_independent_request_discards_stuck_question(self):
        first=self.call('сколько писал supplier@example.invalid 2 недели назад?')
        second=self.call('Что за сообщение мне прислала Быкова?',pending=first.pending,ask=Mock(return_value=plan('overview')))
        self.assertNotIn('несколько периодов',second.text);self.assertFalse(second.pending)

    def test_count_followup_current_and_previous_month_uses_same_sender(self):
        first=self.call('Сколько писем от supplier@example.invalid?')
        for question,expected,absent in [('а в этом месяце?','Текущий','Прошлый'),('а за прошлый месяц?','Прошлый','Текущий')]:
            with self.subTest(question=question):
                reply=self.call(question,context=first.context)
                self.assertIn(expected,reply.text);self.assertNotIn(absent,reply.text)
                self.assertIn('Найдено писем: 1',reply.text)

    def test_twenty_colloquial_date_followups_work_without_another_model_guess(self):
        first=self.call('Сколько писем от supplier@example.invalid?')
        variants=['в этом месяце','а в этом месяце?','и в этом месяце','в текущем месяце',
            'за этот месяц','а за этот месяц','за текущий месяц','а в этом месеце?',
            'в этом месице','в этом месеци','в этом месце','за этот месец',
            'за этот месиц','за этот месац','а за этот месец?',
            'в прошлом месяце','а в прошлом месяце','за прошлый месяц',
            'за прошлый месец','в предыдущем месяце']
        for question in variants:
            with self.subTest(question=question):
                reply=self.call(question,context=first.context,ask=Mock(side_effect=AssertionError('unnecessary model call')))
                self.assertIn('Найдено писем: 1',reply.text)
                expected='Прошлый' if 'прошл' in question or 'предыдущ' in question else 'Текущий'
                self.assertIn(expected,reply.text)

    def test_show_messages_from_person_then_change_period(self):
        first=self.call('Покажи сообщения от supplier@example.invalid',ask=Mock(side_effect=AssertionError('sender is explicit')))
        self.assertIn('Найдено писем: 2',first.text)
        reply=self.call('а в прошлом месяце?',context=first.context,ask=Mock(side_effect=AssertionError('sender is already resolved')))
        self.assertIn('Прошлый',reply.text);self.assertNotIn('Текущий',reply.text)

    def test_followup_replaces_rather_than_adds_previous_period(self):
        first=self.call('Сколько писем от supplier@example.invalid за 2025 год?')
        reply=self.call('а в этом месяце?',context=first.context)
        self.assertIn('Текущий',reply.text);self.assertNotIn('несколько периодов',reply.text)

    def test_twenty_explicit_month_followups_preserve_original_sender(self):
        self.provider.messages['m1']=Mail('m1','supplier@example.invalid','Мартовское','','2024-03-12')
        self.provider.messages['m2']=Mail('m2','supplier@example.invalid','Апрельское','','2024-04-18')
        self.provider.messages['other']=Mail('other','other@example.invalid','Чужое','','2024-04-19')
        initial=self.call('Сколько писем от supplier@example.invalid за март 2024?')
        variants=['в апреле 2024','а в апреле 2024?', 'и в апреле 2024', 'в апреле 2024 года',
                  'а в апреле 2024 года?', 'и в апреле 2024 года', 'за апрель 2024',
                  'а за апрель 2024?', 'и за апрель 2024', 'за апрель 2024 года',
                  'а за апрель 2024 года?', 'и за апрель 2024 года',
                  'В АПРЕЛЕ 2024?', 'ЗА АПРЕЛЬ 2024 ГОДА?', '  в апреле 2024  ',
                  'А в апреле 2024 г?', 'за апрель 2024 год', 'в апреле 2024 году',
                  'А за апрель 2024 год!', 'и в апреле 2024 году?']
        for question in variants:
            with self.subTest(question=question):
                reply=self.call(question,context=initial.context,ask=Mock(side_effect=AssertionError('model should not guess sender')))
                self.assertIn('Найдено писем: 1',reply.text)
                self.assertIn('Апрельское',reply.text);self.assertNotIn('Чужое',reply.text)

    def test_no_prior_or_other_mailbox_context_requires_clarification(self):
        for context in [None,{'source':('exchange','other@example.invalid'),'query_request':'Сколько писем от a@b.invalid?'}]:
            with self.subTest(context=context):
                reply=self.call('а в этом месяце?',context=context)
                self.assertIn('К какому запросу',reply.text)


if __name__=='__main__':unittest.main()

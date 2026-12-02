"""Regression cases for the selected single-model mail assistant.

These tests use only synthetic messages and model stubs; no mailbox is contacted.
"""
import json
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from chat_agent import run, unsupported_action_claim
from chat_draft import find_draft_attachment
from chat_search import Scan
from greeting import compose_body
from mail_provider import Attachment, Mail


class FalseActionClaims(unittest.TestCase):
    def test_first_person_and_passive_claims_are_blocked(self):
        claims = [
            'Я отправил письмо.', 'Я уже выслала письмо.', 'Я переслал сообщение.',
            'Я удалил письмо.', 'Я проверил почту.', 'Я прочитала письмо.',
            'Я нашёл письмо.', 'Я нашла файл.', 'Я прикрепил файл.',
            'Я создал черновик.', 'Я подготовила письмо.', 'Я изменил письмо.',
            'Я разобрал почту.', 'Письмо отправлено.', 'Черновик создан.',
            'Вложение прикреплено.', 'Почта проверена.', 'Файл удалён.',
            'Письма прочитаны.', 'Письмо подготовлено.',
        ]
        for text in claims:
            with self.subTest(text=text):
                self.assertTrue(unsupported_action_claim(text))

    def test_discussion_of_capabilities_and_third_person_is_not_blocked(self):
        texts = [
            'Я могу найти письмо.', 'Я не отправил письмо.',
            'Попросите меня проверить почту.', 'Можно подготовить черновик.',
            'Иван отправил письмо вчера.', 'Отправитель приложил счёт.',
            'Я помогу найти файл.', 'Письмо можно отправить после проверки.',
            'Чтобы найти файл, уточните его название.',
        ]
        for text in texts:
            with self.subTest(text=text):
                self.assertFalse(unsupported_action_claim(text))

    def test_chat_model_cannot_claim_to_have_sent_a_message(self):
        model = Mock(side_effect=[json.dumps({'action': 'chat'}), 'Я отправил письмо.'])
        reply = run('Привет', '', model, 'local', 'model', None, None, '', Mock())
        self.assertIn('не выполнял действий', reply.text)
        self.assertNotIn('Я отправил письмо', reply.text)


class Salutations(unittest.TestCase):
    def test_generic_role_after_greeting_is_not_left_in_body(self):
        openings = ['Уважаемый партнер,', 'Уважаемый партнёр,', 'Уважаемые партнеры,',
                    'Уважаемая коллега,', 'Уважаемые коллеги,', 'Уважаемый клиент,',
                    'Уважаемые клиенты,', 'Уважаемый господин,', 'Уважаемые господа,',
                    'Дорогие коллеги,', 'Дорогой партнер,', 'Уважаемый ПАРТНЕР,',
                    'Уважаемые Коллеги!', 'Уважаемый клиент:', 'Уважаемый партнёр;',
                    'Уважаемый партнер.']
        for opening in openings:
            with self.subTest(opening=opening):
                self.assertEqual(compose_body(opening+'\nОтчёт готов.'),
                                 'Здравствуйте!\n\nОтчёт готов.')

    def test_body_is_preserved(self):
        self.assertIn('партнер согласовал договор',
                      compose_body('Здравствуйте, партнер согласовал договор.'))
        self.assertIn('отдел документооборота проверит счёт',
                      compose_body('Пожалуйста, отдел документооборота проверит счёт.'))

    def test_unrequested_bare_department_signature_is_not_invented(self):
        for signature in ['Отдел документооборота', 'Администрация', 'Бухгалтерия', 'Дирекция']:
            with self.subTest(signature=signature):
                self.assertEqual(compose_body('Документы готовы.\n\n'+signature),
                                 'Здравствуйте!\n\nДокументы готовы.')
                self.assertIn(signature, compose_body('Документы готовы.\n\n'+signature,
                                                     request='Подпиши: '+signature))


class DatedContext(unittest.TestCase):
    def setUp(self):
        self.provider = SimpleNamespace(kind='exchange', mailbox='test@example.invalid')
        self.mail = Mail('a', 'a@example.invalid', 'Договор', 'Текст', '2026-02-15')
        self.context = {'source': ('exchange', 'test@example.invalid'), 'messages': [self.mail]}

    def test_receipt_date_does_not_claim_to_be_send_date(self):
        for question in ['Когда он отправил?', 'Когда она отправила?',
                         'А когда они отправили?', 'когда его отправили?']:
            with self.subTest(question=question):
                reply = run(question, '', Mock(), 'local', 'test', self.provider, None, '',
                            Mock(), context=self.context)
                self.assertIn('Дата получения: 2026-02-15', reply.text)
                self.assertIn('дата отправки отдельно не подтверждена', reply.text)

    def test_several_results_do_not_silently_select_a_date(self):
        self.context['messages'].append(Mail('b', 'b@example.invalid', 'Доставка', '', '2026-03-01'))
        reply = run('Когда он пришёл?', '', Mock(), 'local', 'test', self.provider, None, '',
                    Mock(), context=self.context)
        self.assertIn('несколько писем', reply.text)
        self.assertNotIn('2026-03-01', reply.text)
        self.assertNotIn('2026-02-15', reply.text)


class AttachmentSuggestions(unittest.TestCase):
    def test_semantic_suggestion_is_not_downloaded_or_attached(self):
        mail = Mail('a', 'a@example.invalid', 'Оборудование', '', '2026-11-01',
                    attachments=[Attachment('file', 'Договор.pdf', 10)])
        adapter = Mock(kind='exchange', mailbox='test@example.invalid')
        adapter.scan.return_value = Scan([mail], True, [], 'тест')
        with patch('chat_draft.find_content', return_value=([], [])), \
             patch('semantic_search.similar_messages', return_value=([(mail, .8)], False)):
            with self.assertRaisesRegex(ValueError, 'выберите файл вручную') as error:
                find_draft_attachment(adapter, 'юридический документ покупки', 'unused', endpoint='http://localhost:1234/v1')
        self.assertIn('Договор.pdf', str(error.exception))
        adapter.download.assert_not_called()

    def test_incomplete_mailbox_does_not_select_or_suggest_a_unique_file(self):
        adapter = Mock()
        adapter.scan.return_value = Scan([], False, ['предел'], 'тест')
        with patch('chat_draft.find_content', return_value=([], [])), \
             patch('semantic_search.similar_messages') as semantic:
            with self.assertRaisesRegex(ValueError, 'Поиск файла неполный'):
                find_draft_attachment(adapter, 'договор', 'unused', endpoint='http://localhost:1234/v1')
        semantic.assert_not_called()
        adapter.download.assert_not_called()


class IncorrectChatRouting(unittest.TestCase):
    def test_mail_source_questions_are_sent_to_search(self):
        requests = ['Кто прислал договор?', 'Кто мне прислала договор?',
                    'Кто отправил договор?', 'Кто отправила договор?',
                    'Кто выслал договор?', 'Кто выслала договор?',
                    'От кого пришло договор?', 'Где мой договор?']
        # A document noun makes a bare "where" request explicit; generic
        # "где мой договор" is left to the model rather than forced into search.
        requests = requests[:-1] + ['Где мой документ договор?', 'Где наше письмо договор?']
        for request in requests:
            with self.subTest(request=request):
                mail = Mail('a', 'a@example.invalid', 'договор', 'договор')
                adapter = Mock(kind='exchange', mailbox='test@example.invalid')
                adapter.scan.return_value = Scan([mail], True, [], 'тест')
                provider = SimpleNamespace(kind='exchange', mailbox='test@example.invalid')
                plan = json.dumps({'action': 'chat'})
                with patch('chat_agent.search_adapter', return_value=adapter), \
                     patch('chat_agent.find_content', return_value=([(mail, True, [])], [])):
                    reply = run(request, '', Mock(return_value=plan), 'local', 'test',
                                provider, None, '', Mock())
                self.assertIn('a@example.invalid', reply.text)

    def test_mixed_or_negative_request_is_not_redirected_to_search(self):
        plan = json.dumps({'action': 'chat'})
        for request in ['Кто прислал договор, удали его', 'Кто прислал договор, отправь ответ',
                        'Не ищи, кто прислал договор']:
            with self.subTest(request=request), patch('chat_agent.search_adapter') as adapter:
                model = Mock(side_effect=[plan, 'Уточните запрос.'])
                run(request, '', model, 'local', 'test', None, None, '', Mock())
                adapter.assert_not_called()


if __name__ == '__main__':
    unittest.main()

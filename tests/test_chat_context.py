import unittest
from types import SimpleNamespace
from unittest.mock import Mock
from chat_agent import run
from mail_provider import Mail,Attachment

class ChatContextTests(unittest.TestCase):
    def setUp(self):
        self.mail=Mail('1','anna@example.invalid','Договор','Текст','2026-02-15',attachments=[Attachment('a','Договор.pdf',10)])
        self.provider=SimpleNamespace(kind='exchange',mailbox='test@example.invalid')
        self.context={'source':('exchange','test@example.invalid'),'messages':[self.mail]}
    def test_everyday_followups_use_verified_previous_letter(self):
        questions=['А когда?', 'Когда?', 'И когда это было?', 'а когда он его прислал?',
            'когда его прислали?', 'когда она отправила?', 'Когда письмо пришло?',
            'когда документ был?', 'а когда файл был получен?', 'когда он отправил?',
            'Кто прислал?', 'А кто это отправил?', 'и кто прислал?', 'кто отправил?',
            'Что было во вложении?', 'а что прикреплено?', 'что приложено?',
            'и что было во вложении?', 'а когда его отправили?', 'Когда письмо получено?']
        for question in questions:
            with self.subTest(question=question):
                model=Mock(side_effect=AssertionError('follow-up must use verified data'))
                reply=run(question,'',model,'local','test',self.provider,None,'',Mock(),context=self.context)
                if 'когда' in question.casefold(): self.assertIn('2026-02-15',reply.text)
                if 'кто' in question.casefold(): self.assertIn('anna@example.invalid',reply.text)
                if any(term in question.casefold() for term in ('вложени','прикреплено','приложено')): self.assertIn('Договор.pdf',reply.text)
                self.assertNotIn('Фрагмент:',reply.text);self.assertNotIn('Текст письма',reply.text)
                model.assert_not_called()
    def test_multiple_previous_letters_need_clarification(self):
        self.context['messages'].append(Mail('2','other@example.invalid','Второй','', '2026-03-01'))
        reply=run('А когда?','',Mock(),'local','test',self.provider,None,'',Mock(),context=self.context)
        self.assertIn('несколько писем',reply.text);self.assertNotIn('2026-02-15',reply.text)
    def test_select_previous_result_then_follow_up(self):
        self.context['messages'].append(Mail('2','other@example.invalid','Второй','', '2026-03-01'))
        for selection in ['второе','второй','2','а второе','покажи второй вариант','второе когда?']:
            with self.subTest(selection=selection):
                chosen=run(selection,'',Mock(side_effect=AssertionError('unexpected model')),'local','test',self.provider,None,'',Mock(),context=self.context)
                self.assertIn('other@example.invalid',chosen.text)
                follow=run('А когда?','',Mock(),'local','test',self.provider,None,'',Mock(),context=chosen.context)
                self.assertIn('2026-03-01',follow.text)
                self.assertNotIn('anna@example.invalid',follow.text)
    def test_selected_semantic_result_remains_uncertain(self):
        self.context['match_type']='semantic'
        self.context['messages'].append(Mail('2','other@example.invalid','Второй','', '2026-03-01'))
        chosen=run('второе','',Mock(),'local','test',self.provider,None,'',Mock(),context=self.context)
        self.assertIn('возможный вариант',chosen.text)
        follow=run('а когда?','',Mock(),'local','test',self.provider,None,'',Mock(),context=chosen.context)
        self.assertIn('возможному совпадению',follow.text)
    def test_missing_result_number_asks_for_valid_number(self):
        reply=run('третье','',Mock(),'local','test',self.provider,None,'',Mock(),context=self.context)
        self.assertIn('нет',reply.text)
    def test_twenty_followups_keep_semantic_uncertainty(self):
        self.context['match_type']='semantic'
        questions=['А когда?', 'Когда?', 'И когда это было?', 'а когда он его прислал?',
            'когда его прислали?', 'когда она отправила?', 'Когда письмо пришло?',
            'когда документ был?', 'а когда файл был получен?', 'когда он отправил?',
            'Кто прислал?', 'А кто это отправил?', 'и кто прислал?', 'кто отправил?',
            'Что было во вложении?', 'а что прикреплено?', 'что приложено?',
            'и что было во вложении?', 'а когда его отправили?', 'Когда письмо получено?']
        for question in questions:
            with self.subTest(question=question):
                reply=run(question,'',Mock(side_effect=AssertionError('model must not be called')),'local','test',self.provider,None,'',Mock(),context=self.context)
                self.assertIn('возможному совпадению',reply.text)
                self.assertIn('проверьте',reply.text)
                if 'когда' in question.casefold():self.assertIn('2026-02-15',reply.text)
                self.assertEqual(reply.context['match_type'],'semantic')
    def test_colloquial_source_and_attachment_followups(self):
        for query in ['кто его отправил?', 'кто её прислал?', 'от кого письмо?',
                      'от кого это письмо?', 'какое вложение?', 'какое там вложение?']:
            with self.subTest(query=query):
                reply=run(query,'',Mock(side_effect=AssertionError('unexpected model')),'local','test',self.provider,None,'',Mock(),context=self.context)
                if 'вложение' in query:self.assertIn('Договор.pdf',reply.text)
                else:self.assertIn('anna@example.invalid',reply.text)
    def test_followups_answer_requested_fields_only(self):
        cases=[('кто отправил?',('anna@example.invalid',),('2026-02-15','Договор.pdf')),
               ('кто прислал и когда?',('anna@example.invalid','2026-02-15'),('Договор.pdf',)),
               ('а когда?',('2026-02-15',),('anna@example.invalid','Договор.pdf')),
               ('какое там вложение?',('Договор.pdf',),('anna@example.invalid','2026-02-15'))]
        for query,required,forbidden in cases:
            with self.subTest(query=query):
                reply=run(query,'',Mock(side_effect=AssertionError('unexpected model')),'local','test',self.provider,None,'',Mock(),context=self.context)
                for value in required:self.assertIn(value,reply.text)
                for value in forbidden:self.assertNotIn(value,reply.text)
                self.assertNotIn('Текст',reply.text)
                self.assertEqual(reply.context,self.context)
    def test_attachment_content_is_not_claimed_without_reading(self):
        reply=run('что было во вложении?','',Mock(),'local','test',self.provider,None,'',Mock(),context=self.context)
        self.assertIn('Договор.pdf',reply.text)
        self.assertIn('не проверялось',reply.text)
    def test_another_mailbox_cannot_reuse_old_context(self):
        provider=SimpleNamespace(kind='exchange',mailbox='other@example.invalid')
        model=Mock(return_value='{"action":"clarify","question":"О каком письме речь?"}')
        reply=run('А когда?','',model,'local','test',provider,None,'',Mock(),context=self.context)
        self.assertNotIn('anna@example.invalid',reply.text);self.assertTrue(reply.pending)
    def test_no_provider_cannot_reuse_old_context(self):
        model=Mock(return_value='{"action":"clarify","question":"О каком письме речь?"}')
        reply=run('А когда?','',model,'local','test',None,None,'',Mock(),context=self.context)
        self.assertNotIn('anna@example.invalid',reply.text)

if __name__=='__main__':unittest.main()

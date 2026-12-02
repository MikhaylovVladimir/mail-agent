"""Compare exact attachments from previous mailbox results, never by guess."""
import unittest
from unittest.mock import Mock

from chat_mail_compare import compare_history,is_history_comparison
from chat_search import Scan
from mail_provider import Attachment,Mail


class MailComparisonTests(unittest.TestCase):
    def setUp(self):
        self.left=Mail('old','a@example.invalid','Старый','', '2024-01-01',attachments=[Attachment('a','смета.txt',10)])
        self.right=Mail('new','a@example.invalid','Новый','', '2024-02-01',attachments=[Attachment('b','смета.txt',10)])
        self.context={'source':('exchange','u@example.invalid'),'messages':[self.right],
                      'result_pool':[self.left,self.right],'selected_id':'new'}
        self.current=('exchange','u@example.invalid')
        self.adapter=Mock();self.adapter.scan.return_value=Scan([self.left,self.right],True,[],'synthetic')
        self.adapter.download.side_effect=lambda mid,aid: {'old':'Сумма: 100','new':'Сумма: 200'}[mid].encode('utf-8')

    def test_twenty_comparison_phrases_reference_prior_result(self):
        questions=['сравни с первым','сравни с первым?', 'а сравни с первым','сравните с первым',
            'чем отличается от первого?', 'а чем отличается от первого?', 'и чем отличается от первого',
            'что изменилось от первого', 'сравни со вторым', 'сравни с третьим',
            'чем отличается от второго', 'чем отличается от третьего', 'сравните с третьим',
            'что изменилось от второго', 'что изменилось от третьего', 'СРАВНИ С ПЕРВЫМ',
            'сравни с первой', 'чем отличается от первой', 'а сравните с первой?', 'и сравни с первым']
        for question in questions:
            with self.subTest(question=question):self.assertTrue(is_history_comparison(question))

    def test_exact_files_are_compared_and_attributed(self):
        text=compare_history('чем отличается от первого?',self.context,self.current,self.adapter)
        for item in ['Сумма: 100','Сумма: 200','Старый','Новый','a@example.invalid']:
            self.assertIn(item,text)
        self.assertEqual(self.adapter.download.call_count,2)
        self.assertIn('дата получения не доказывает порядок версий',text)

    def test_no_context_no_selected_or_different_mailbox_does_not_read_mail(self):
        cases=[(None,self.current),(self.context,('exchange','other@example.invalid')),
               (dict(self.context,selected_id='missing'),self.current)]
        for context,current in cases:
            with self.subTest(context=context,current=current):
                result=compare_history('сравни с первым',context,current,self.adapter)
                self.assertIn('Сначала',result)
        self.adapter.scan.assert_not_called()

    def test_two_files_in_one_mail_require_explicit_user_choice(self):
        self.left.attachments.append(Attachment('other','другая.txt',5))
        result=compare_history('сравни с первым',self.context,self.current,self.adapter)
        self.assertIn('вручную',result);self.adapter.scan.assert_not_called()

    def test_signature_images_do_not_force_ambiguous_selection(self):
        self.left.attachments.append(Attachment('logo','logo.png',10,signature_decoration=True))
        result=compare_history('сравни с первым',self.context,self.current,self.adapter)
        self.assertIn('Сумма: 100',result)

    def test_changed_or_removed_message_never_downloads_wrong_file(self):
        changed=Mail('old','a@example.invalid','Старый','','2024-01-01',attachments=[Attachment('changed','смета.txt',10)])
        self.adapter.scan.return_value=Scan([changed,self.right],True,[],'synthetic')
        result=compare_history('сравни с первым',self.context,self.current,self.adapter)
        self.assertIn('изменилось',result);self.adapter.download.assert_not_called()

    def test_partial_scan_warns_and_semantic_suggestions_remain_uncertain(self):
        self.adapter.scan.return_value=Scan([self.left,self.right],False,['ограничено'],'synthetic')
        self.context['match_type']='semantic'
        result=compare_history('сравни с первым',self.context,self.current,self.adapter)
        self.assertIn('неполным',result);self.assertIn('возможные совпадения',result)

    def test_same_or_missing_number_does_not_fetch(self):
        for question,part in [('сравни со вторым','одно и то же'),('сравни с третьим','нет')]:
            with self.subTest(question=question):self.assertIn(part,compare_history(question,self.context,self.current,self.adapter))
        self.adapter.scan.assert_not_called()

    def test_inaccessible_attachment_does_not_claim_comparison(self):
        self.adapter.download.side_effect=RuntimeError('offline')
        result=compare_history('сравни с первым',self.context,self.current,self.adapter)
        self.assertIn('не выполнено',result);self.assertNotIn('совпадают',result)


if __name__=='__main__':unittest.main()

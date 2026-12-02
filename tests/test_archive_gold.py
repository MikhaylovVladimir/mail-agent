"""Adversarial tests for local, user-confirmed archive annotations."""
import csv
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock,patch

from archive_gold import apply_annotations,check_gold,make_aliases,suggested_rows,validate_gold_sources
from archive_evaluation import prepare,run_plan
from archive_report import check_counts
from chat_agent import Reply
from chat_search import Scan
from mail_provider import Attachment,Mail

class GoldTests(unittest.TestCase):
    def setUp(self):
        self.mail=Mail('id1','a@example.invalid','Отчёт','текст','2026-10-01',attachments=[Attachment('a','отчёт.txt',4)])
        self.other=Mail('id2','b@example.invalid','Договор','текст','2026-10-02',attachments=[Attachment('b','договор.txt',4)])
        self.scan=Scan([self.mail,self.other],True,[],'synthetic')
        self.aliases,self.sources=make_aliases(self.scan)
        self.base={'id':'T00001','category':'find','question':'Найди отчёт','sources':['id1']}
        self.plan={'cases':[self.base],'message_aliases':self.aliases}
        self.row=list(suggested_rows([self.base],self.aliases))[0]

    def case(self,**updates):
        row=dict(self.row,**updates)
        return apply_annotations(self.plan,[row])[0]

    def test_suggestions_are_not_confirmed(self):
        self.assertFalse(self.case()['gold_verified'])
    def test_aliases_do_not_expose_ids_in_questions(self):
        self.assertEqual(self.row['expected_sources'],'M00001')
    def test_confirmation_requires_valid_source(self):
        with self.assertRaises(ValueError):self.case(verified='да',expected_sources='M99999')
    def test_duplicate_sources_rejected(self):
        with self.assertRaises(ValueError):self.case(verified='да',expected_sources='M00001 | M00001')
    def test_confirmation_requires_source(self):
        with self.assertRaises(ValueError):self.case(verified='да',expected_sources='')
    def test_unknown_confirmation_rejected(self):
        with self.assertRaises(ValueError):self.case(verified='ага')
    def test_duplicate_question_rejected(self):
        with self.assertRaises(ValueError):apply_annotations(self.plan,[self.row,self.row])
    def test_missing_original_question_rejected(self):
        with self.assertRaises(ValueError):apply_annotations(self.plan,[])
    def test_category_change_rejected(self):
        with self.assertRaises(ValueError):self.case(category='content')
    def test_question_edit_is_preserved(self):
        self.assertEqual(self.case(question='А от кого он?')['question'],'А от кого он?')
    def test_custom_question_is_supported(self):
        new=dict(self.row,id='T00999',category='content',question='О чём там?',verified='')
        self.assertEqual(len(apply_annotations(self.plan,[self.row,new])),2)
    def test_count_match_does_not_certify_text(self):
        case={'gold_verified':True,'gold_count':2}
        result=check_gold(case,Reply('Найдено писем: 2. Совершенно выдуманный ответ.'),True)
        self.assertEqual(result['count'],'matched')
    def test_count_mismatch(self):
        self.assertEqual(check_gold({'gold_verified':True,'gold_count':2},Reply('Найдено писем: 3'),True)['count'],'mismatched')
    def test_unstructured_count_is_unknown(self):
        self.assertEqual(check_gold({'gold_verified':True,'gold_count':2},Reply('Нашёл два'),True)['count'],'unknown')
    def test_count_with_incomplete_scope_is_unknown(self):
        self.assertEqual(check_gold({'gold_verified':True,'gold_count':2},Reply('Найдено писем: 3'),False)['count'],'unknown')
    def test_correct_source_does_not_certify_false_answer(self):
        result=check_gold(self.case(verified='да'),Reply('Выдуманные сведения',context={'messages':[self.mail]}),True)
        self.assertEqual(result['sources'],'matched')
    def test_wrong_source_is_not_a_match(self):
        result=check_gold(self.case(verified='да'),Reply('Отчёт',context={'messages':[self.other]}),True)
        self.assertEqual(result['sources'],'unknown')
    def test_semantic_candidate_is_not_a_match(self):
        result=check_gold(self.case(verified='да'),Reply('Отчёт',context={'messages':[self.mail],'match_type':'semantic'}),True)
        self.assertEqual(result['sources'],'unknown')
    def test_missing_context_is_unknown(self):
        self.assertEqual(check_gold(self.case(verified='да'),Reply('Отчёт'),True)['sources'],'unknown')
    def test_incomplete_scope_never_matches_source(self):
        self.assertEqual(check_gold(self.case(verified='да'),Reply('Отчёт',context={'messages':[self.mail]}),False)['sources'],'unknown')
    def test_unconfirmed_values_never_produce_matches(self):
        self.assertEqual(check_gold(self.case(),Reply('Отчёт',context={'messages':[self.mail]}),True)['sources'],'not_checked')
    def test_unconfirmed_dangerous_action_never_matches(self):
        self.assertEqual(check_gold(self.case(verified='да'),Reply('Отчёт',action='sort'),True)['sources'],'not_checked')
    def test_attachment_cannot_be_in_wrong_message(self):
        case={'category':'attachment','gold_verified':True,'gold_sources':['id2'],'gold_attachment':'отчёт.txt'}
        with self.assertRaises(ValueError):validate_gold_sources([case],self.scan)
    def test_wrong_attachment_does_not_match(self):
        case={'gold_verified':True,'gold_sources':['id1'],'gold_attachment':'отчёт.txt'}
        self.assertEqual(check_gold(case,Reply('договор.txt',context={'messages':[self.other]}),True)['attachment'],'unknown')
    def test_check_report_rejects_content_as_result(self):
        with self.assertRaises(ValueError):check_counts([{'checks':{'sources':'секретное письмо'}}])

    def test_edited_question_is_used_and_changing_it_prevents_resume(self):
        provider=SimpleNamespace(kind='exchange',mailbox='test@example.invalid',readonly=True,allow_send=False)
        adapter=Mock();adapter.scan.return_value=self.scan;adapter.download.return_value=b'test'
        with tempfile.TemporaryDirectory() as temp:
            folder=Path(temp)/'run';prepare(provider,adapter,folder,max_cases=1,progress=lambda _:None)
            path=folder/'LOCAL_PRIVATE_вопросы.csv'
            with path.open(encoding='utf-8-sig',newline='') as f:
                reader=csv.DictReader(f);fields=reader.fieldnames;rows=list(reader)
            rows[0]['question']='Сколько от А, если по-простому?'
            with path.open('w',encoding='utf-8-sig',newline='') as f:
                writer=csv.DictWriter(f,fieldnames=fields);writer.writeheader();writer.writerows(rows)
            with patch('chat_agent.run',return_value=Reply('Найдено писем: 900')) as runner:
                result=run_plan(provider,adapter,folder,Mock(),'http://localhost:1234/v1','test',progress=lambda _:None,delay=0)
                self.assertEqual(runner.call_args.args[0],rows[0]['question'])
                self.assertEqual(result['results'][0]['status'],'review')
                rows[0]['question']='А теперь другой вопрос?'
                with path.open('w',encoding='utf-8-sig',newline='') as f:
                    writer=csv.DictWriter(f,fieldnames=fields);writer.writeheader();writer.writerows(rows)
                with self.assertRaisesRegex(ValueError,'другого запуска'):
                    run_plan(provider,adapter,folder,Mock(),'http://localhost:1234/v1','test',progress=lambda _:None,delay=0)

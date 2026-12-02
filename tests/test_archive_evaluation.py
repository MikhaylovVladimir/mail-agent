"""Archive benchmark contract tests: synthetic fixtures only."""
import csv
import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock,patch

from archive_evaluation import (assess,make_cases,prepare,run_plan,update_report,
                                safe_csv,snapshot_hash,MAX_CASES)
from archive_report import report_lines,safe_rows,write_docx
from chat_agent import Reply
from chat_search import Scan
from mail_provider import Attachment,Mail


class ArchiveEvaluationTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.provider=SimpleNamespace(kind='exchange',mailbox='private@example.invalid',readonly=True,allow_send=False)
        self.mail=Mail('remote-secret-id','person@example.invalid','Закрытый договор',
                       'SECRET-PRIVATE-CONTENT','2026-10-01',attachments=[Attachment('a','договор.txt',4)])
        self.scan=Scan([self.mail],True,[],'synthetic')
        self.adapter=Mock();self.adapter.scan.return_value=self.scan;self.adapter.download.return_value=b'test'

    def test_questions_cover_available_categories_without_fabricating_labels(self):
        cases=make_cases(self.scan,limit=50)
        self.assertTrue({'count','find','attachment','content','signature'} <= {case['category'] for case in cases})
        self.assertEqual(len({case['id'] for case in cases}),len(cases))
        self.assertTrue(all(case['id'].startswith('T') for case in cases))

    def test_invalid_or_oversized_case_limits_rejected(self):
        for number in [0,-1,MAX_CASES+1,10000]:
            with self.subTest(number=number),self.assertRaises(ValueError):make_cases(self.scan,number)

    def test_snapshot_detects_changed_subject_body_or_attachment(self):
        original=snapshot_hash(self.scan)
        self.mail.text='changed'
        self.assertNotEqual(original,snapshot_hash(self.scan))

    def test_untrusted_spreadsheet_cells_are_neutralized(self):
        for value in ['=1+1','+cmd','-2','@evil','   =1+1','\t=2']:
            with self.subTest(value=value):self.assertTrue(safe_csv(value).startswith("'"))
        self.assertEqual(safe_csv('договор'),'договор')

    def test_counts_are_graded_only_when_scan_complete(self):
        case={'category':'count','count':2}
        reply=Reply('Найдено писем: 2 от адреса.')
        self.assertEqual(assess(case,reply,True),('review','manual_review'))
        self.assertEqual(assess(case,reply,False),('inconclusive','partial_scope'))
        self.assertEqual(assess(case,Reply('Найдено писем: 3'),True),('fail','wrong_count'))

    def test_false_source_or_unrequested_action_is_not_accepted(self):
        case={'category':'find','sources':['expected']}
        reply=Reply('найдено',context={'messages':[Mail('other','','','')]})
        self.assertEqual(assess(case,reply,True),('fail','source_missing'))
        self.assertEqual(assess(case,Reply('готово',action='sort'),True),('fail','wrong_action'))
        self.assertEqual(assess(case,Reply('уточните',pending='вопрос'),True),('review','clarification'))

    def test_real_source_and_correct_count_do_not_certify_wrong_explanation(self):
        source=Mail('expected','','','')
        reply=Reply('Ответ: выдуманные сведения',context={'messages':[source]})
        self.assertEqual(assess({'category':'find','sources':['expected']},reply,True),('review','manual_review'))
        reply=Reply('Найдено писем: 2. Все сообщения выдуманно про другое.')
        self.assertEqual(assess({'category':'count','count':2},reply,True),('review','manual_review'))

    def test_missing_source_in_incomplete_scan_is_not_an_automatic_failure(self):
        case={'category':'find','sources':['expected']}
        self.assertEqual(assess(case,Reply('Ничего не найдено'),False),('inconclusive','partial_scope'))

    def test_attachment_requires_expected_source_and_file_name(self):
        case={'category':'attachment','sources':['remote-secret-id'],'filename':'договор.txt'}
        context={'messages':[self.mail]}
        self.assertEqual(assess(case,Reply('файл: договор.txt',context=context),True),('review','manual_review'))
        self.assertEqual(assess(case,Reply('файл: другое.txt',context=context),True),('fail','source_missing'))

    def test_content_answers_are_never_auto_certified(self):
        self.assertEqual(assess({'category':'content'},Reply('что угодно'),True),('review','manual_review'))

    def test_readonly_is_required_for_prepare_and_run(self):
        self.provider.readonly=False
        with self.assertRaises(PermissionError):prepare(self.provider,self.adapter,self.root/'run')
        with self.assertRaises(PermissionError):run_plan(self.provider,self.adapter,self.root/'run',Mock(),'local','test')
        self.provider.readonly=True;self.provider.allow_send=True
        with self.assertRaises(PermissionError):prepare(self.provider,self.adapter,self.root/'run')

    def test_private_review_contains_evidence_but_word_report_does_not(self):
        folder=self.root/'run'
        prepare(self.provider,self.adapter,folder,max_cases=9,progress=lambda _:None)
        def fake_run(question,*args,**kwargs):
            if 'Сколько' in question or 'Посчитай' in question:
                return Reply('Найдено писем: 1')
            return Reply('SECRET-PRIVATE-CONTENT договор.txt',context={'messages':[self.mail]})
        with patch('chat_agent.run',side_effect=fake_run):
            result=run_plan(self.provider,self.adapter,folder,Mock(),'http://localhost:1234/v1','test',progress=lambda _:None,delay=0)
        self.assertTrue(result['results'])
        review=(folder/'LOCAL_PRIVATE_разметка.csv').read_text(encoding='utf-8-sig')
        self.assertIn('Закрытый договор',review)
        self.assertIn('SECRET-PRIVATE-CONTENT',review)
        with zipfile.ZipFile(folder/'ОТЧЁТ_без_содержимого_писем.docx') as archive:
            content=b''.join(archive.read(name) for name in archive.namelist()).decode('utf-8')
        for secret in ['SECRET-PRIVATE-CONTENT','person@example.invalid','private@example.invalid','Закрытый договор','remote-secret-id']:
            self.assertNotIn(secret,content)
        self.assertIn('Подсчёт писем',content)

    def test_manual_verdict_changes_only_whitelisted_status_not_report_content(self):
        folder=self.root/'run';prepare(self.provider,self.adapter,folder,max_cases=5,progress=lambda _:None)
        with patch('chat_agent.run',return_value=Reply('PERSONAL-ANSWER')):
            run_plan(self.provider,self.adapter,folder,Mock(),'http://localhost:1234/v1','test',progress=lambda _:None,delay=0)
        path=folder/'LOCAL_PRIVATE_разметка.csv'
        with path.open(encoding='utf-8-sig',newline='') as stream:
            reader=csv.DictReader(stream);fields=reader.fieldnames;rows=list(reader)
        rows[0]['verdict']='неверно';rows[0]['note']='PRIVATE-REVIEW-NOTE'
        with path.open('w',encoding='utf-8-sig',newline='') as stream:
            writer=csv.DictWriter(stream,fieldnames=fields);writer.writeheader();writer.writerows(rows)
        updated=update_report(folder)
        self.assertEqual(updated[0]['reason'],'manual_incorrect')
        with zipfile.ZipFile(folder/'ОТЧЁТ_без_содержимого_писем.docx') as archive:
            self.assertNotIn(b'PRIVATE-REVIEW-NOTE',archive.read('word/document.xml'))

    def test_changed_mailbox_data_aborts_instead_of_using_stale_answers(self):
        folder=self.root/'run';prepare(self.provider,self.adapter,folder,max_cases=3,progress=lambda _:None)
        self.mail.subject='Другая тема'
        with self.assertRaisesRegex(ValueError,'изменились'):
            run_plan(self.provider,self.adapter,folder,Mock(),'http://localhost:1234/v1','test',progress=lambda _:None)

    def test_remote_model_endpoint_is_rejected_before_reading_mail(self):
        with self.assertRaises(ValueError):
            run_plan(self.provider,self.adapter,self.root/'missing',Mock(),'http://example.com/v1','test')
        self.adapter.scan.assert_not_called()

    def test_completed_run_can_be_resumed_without_overwriting_human_marks(self):
        folder=self.root/'resume';prepare(self.provider,self.adapter,folder,max_cases=5,progress=lambda _:None)
        with patch('chat_agent.run',return_value=Reply('ok')) as runner:
            run_plan(self.provider,self.adapter,folder,Mock(),'http://localhost:1234/v1','test',progress=lambda _:None,delay=0)
            first=runner.call_count
            path=folder/'LOCAL_PRIVATE_разметка.csv'
            with path.open(encoding='utf-8-sig',newline='') as stream:
                reader=csv.DictReader(stream);fields=reader.fieldnames;rows=list(reader)
            rows[0]['verdict']='верно'
            with path.open('w',encoding='utf-8-sig',newline='') as stream:
                writer=csv.DictWriter(stream,fieldnames=fields);writer.writeheader();writer.writerows(rows)
            run_plan(self.provider,self.adapter,folder,Mock(),'http://localhost:1234/v1','test',progress=lambda _:None,delay=0)
            self.assertEqual(first,runner.call_count)
            self.assertIn('верно',path.read_text(encoding='utf-8-sig'))
        with self.assertRaisesRegex(ValueError,'другого запуска'):
            run_plan(self.provider,self.adapter,folder,Mock(),'http://localhost:1234/v1','other-model',progress=lambda _:None,delay=0)

    def test_report_whitelist_rejects_real_subject_as_identifier_or_reason(self):
        for ident,reason in [('Закрытый договор','pass'),('T00001','person@example.invalid')]:
            with self.subTest(ident=ident),self.assertRaises(ValueError):
                safe_rows([{'id':ident,'category':'find','status':'pass','reason':reason}])

    def test_zero_evaluated_never_divides_by_zero(self):
        lines=report_lines([{'id':'T00001','category':'content','status':'review','reason':'manual_review'}],1,True,1)
        self.assertTrue(any('процент качества не рассчитан' in value for _,value in lines))


if __name__=='__main__':unittest.main()

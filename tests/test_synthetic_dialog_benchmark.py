"""The benchmark must never confuse a partial signal with answer correctness."""
import tempfile
import unittest
from pathlib import Path

from chat_agent import Reply
from mail_provider import Mail
from synthetic_dialog_benchmark import check_turn,make_provider,run_case,statistics_for,write_summary
from synthetic_dialog_corpus import build_corpus,corpus_hash


class SyntheticBenchmarkTests(unittest.TestCase):
    def test_corpus_is_deterministic_unique_and_split_by_mailbox(self):
        corpus=build_corpus()
        self.assertEqual(corpus_hash(corpus),corpus_hash(build_corpus()))
        self.assertEqual(len(corpus['worlds']),24);self.assertEqual(len(corpus['cases']),144)
        self.assertEqual(len({x['id'] for x in corpus['cases']}),144)
        dev={c['world'] for c in corpus['cases'] if c['split']=='development'}
        hold={c['world'] for c in corpus['cases'] if c['split']=='holdout'}
        self.assertFalse(dev & hold)
        self.assertEqual((len(dev),len(hold)),(16,8))

    def test_correct_source_with_false_answer_requires_review(self):
        reply=Reply('Найдено писем: 1. Несуществующий факт.',context={'messages':[Mail('march','','','')]})
        status,checks=check_turn({'action':'answer','count':1,'source_ids':['march']},reply)
        self.assertEqual(status,'manual_review');self.assertTrue(all(checks.values()))

    def test_matching_heading_with_wrong_or_extra_source_is_a_mismatch(self):
        for ids in [['other'],['march','other'],[]]:
            with self.subTest(ids=ids):
                reply=Reply('Найдено писем: 1',context={'messages':[Mail(i,'','','') for i in ids]})
                status,checks=check_turn({'count':1,'source_ids':['march']},reply)
                self.assertEqual(status,'mismatch');self.assertFalse(checks['sources'])

    def test_semantic_suggestions_do_not_count_as_confirmed_source(self):
        reply=Reply('Возможно',context={'messages':[Mail('march','','','')],'match_type':'semantic'})
        status,checks=check_turn({'source_ids':['march']},reply)
        self.assertEqual(status,'manual_review');self.assertIsNone(checks['sources'])

    def test_missing_fact_is_never_automatically_marked_correct(self):
        for text in ['Информации нет','Оплатил Иван','неизвестно']:
            status,checks=check_turn({'semantic_review':'Нет данных'},Reply(text))
            self.assertEqual(status,'manual_review');self.assertEqual(checks,{})

    def test_wrong_count_and_unrequested_actions_fail_checks(self):
        self.assertEqual(check_turn({'count':3},Reply('Найдено писем: 1'))[0],'mismatch')
        self.assertEqual(check_turn({'no_mutation':True},Reply('делаю',action='sort'))[0],'mismatch')
        self.assertEqual(check_turn({'no_mutation':True},Reply('Я удалил письма.'))[0],'mismatch')

    def test_unique_attachment_name_is_checked_separately(self):
        expected={'source_ids':['march'],'filename':'счёт.txt'}
        reply=Reply('Письмо найдено',context={'messages':[Mail('march','','','')]})
        status,checks=check_turn(expected,reply)
        self.assertEqual(status,'mismatch');self.assertFalse(checks['filename'])

    def test_synthetic_provider_forbids_send_and_changes(self):
        world=build_corpus()['worlds'][0]
        with tempfile.TemporaryDirectory() as root:
            provider=make_provider(Path(root),world)
            with self.assertRaises(RuntimeError):provider.send('a','b','c',[])
            with self.assertRaises(RuntimeError):provider.classify('march','Работа')

    def test_failed_first_step_blocks_dependent_followup(self):
        corpus=build_corpus();case=next(c for c in corpus['cases'] if c['category']=='date_followup')
        with tempfile.TemporaryDirectory() as root:
            result=run_case(case,corpus['worlds'][0],Path(root),'local','test',ask=lambda *args:'invalid')
        self.assertEqual(result['turns'][0]['status'],'technical_error')
        self.assertEqual(result['turns'][1]['status'],'blocked')

    def test_metrics_keep_unknown_and_failures_separate(self):
        rows=[{'category':'search','turns':[{'status':'manual_review','seconds':1,'checks':{'sources':None}},
              {'status':'mismatch','seconds':2,'checks':{'sources':False}},
              {'status':'manual_review','seconds':3,'checks':{'sources':True}}]}]
        stats=statistics_for(rows)
        self.assertEqual(stats['checks']['sources'],{'undetermined':1,'failed':1,'passed':1})
        self.assertEqual(stats['category_status']['search'],{'manual_review':2,'mismatch':1})

    def test_readable_summary_does_not_claim_overall_answer_accuracy(self):
        rows=[{'id':'T001','category':'search','turns':[{'turn':1,'status':'manual_review','seconds':1,
              'checks':{'sources':True}}]}]
        report={'model':'test','split':'holdout','results':rows,'planned_cases':1,'statistics':statistics_for(rows)}
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'report.md';write_summary(path,report);text=path.read_text(encoding='utf-8')
        self.assertIn('не означает правильности всего ответа',text)
        self.assertIn('смысл ответов ещё не проверен',text)


if __name__=='__main__':unittest.main()

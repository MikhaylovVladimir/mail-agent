"""Ensure a selected source or an omitted difference cannot be a false pass."""
import json
import tempfile
import unittest
from pathlib import Path

from evaluate_mail_versions import assess_comparison,run_world
from synthetic_dialog_corpus import build_corpus


class VersionsBenchmarkTests(unittest.TestCase):
    def test_all_values_and_sources_are_required(self):
        parts=('Сумма 100','Сумма 200','Старый','Новый')
        self.assertTrue(assess_comparison(' '.join(parts),*parts))
        for index in range(4):
            text=' '.join(value for i,value in enumerate(parts) if i!=index)
            with self.subTest(index=index):self.assertFalse(assess_comparison(text,*parts))
        self.assertFalse(assess_comparison(' '.join(parts)+' не выполнено',*parts))

    def test_full_conversation_uses_only_synthetic_mail(self):
        world=build_corpus()['worlds'][0]
        ask=lambda *args:json.dumps({'action':'count','sender':'worker01@example.invalid','query':'','question':''})
        with tempfile.TemporaryDirectory() as folder:
            result=run_world(world,Path(folder),'local','test',ask)
        self.assertEqual([step['step'] for step in result['steps']],['search_sender','choose_first','choose_newer','compare_attachments'])
        self.assertTrue(all(step['structural_match'] for step in result['steps']))

    def test_failure_does_not_count_unexecuted_steps_as_pass(self):
        world=build_corpus()['worlds'][0]
        with tempfile.TemporaryDirectory() as folder:
            result=run_world(world,Path(folder),'local','test',lambda *args:'invalid')
        self.assertFalse(any(step['step']=='compare_attachments' for step in result['steps']))
        self.assertIsNone(result['steps'][-1]['structural_match'])


if __name__=='__main__':unittest.main()

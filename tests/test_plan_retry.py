"""Malformed plans are retried once and never executed without validation."""
import json
import unittest
from unittest.mock import Mock
from chat_agent import request_plan


class PlanRetryTests(unittest.TestCase):
    def test_fifteen_malformed_plans_recover_with_a_valid_second_plan(self):
        invalid = ['', 'not json', '{', '[]', 'null', '42', '{}',
                   '{"action":"shell"}', '{"action":"send"}',
                   '{"action":"find","query":42}', '{"action":"count","sender":null}',
                   '{"action":"find","question":[]}', '{"action":"find","query":"'+('x'*501)+'"}',
                   '{"action":false}', '{"action":"draft","sender":true}']
        valid = json.dumps({'action': 'find', 'query': 'договор'})
        for first in invalid:
            with self.subTest(first=first[:30]):
                ask = Mock(side_effect=[first, valid])
                result = request_plan(ask, 'local', 'model', 'Найди договор')
                self.assertEqual(result['action'], 'find')
                self.assertEqual(result['query'], 'договор')
                self.assertEqual(ask.call_count, 2)
                self.assertIn('JSON', ask.call_args_list[1].args[2])

    def test_two_invalid_plans_are_rejected(self):
        ask = Mock(side_effect=['not json', '{"action":"shell"}'])
        with self.assertRaises(ValueError):
            request_plan(ask, 'local', 'model', 'Найди договор')
        self.assertEqual(ask.call_count, 2)

    def test_valid_plan_is_not_retried(self):
        ask = Mock(return_value='{"action":"clarify","question":"Какой файл?"}')
        self.assertEqual(request_plan(ask, 'local', 'model', 'Где файл?')['action'], 'clarify')
        ask.assert_called_once()

    def test_network_error_does_not_cause_an_unbounded_retry(self):
        ask = Mock(side_effect=TimeoutError('offline'))
        with self.assertRaises(TimeoutError):
            request_plan(ask, 'local', 'model', 'Где файл?')
        ask.assert_called_once()


if __name__ == '__main__':
    unittest.main()

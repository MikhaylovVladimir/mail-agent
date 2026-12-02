"""Small, explicit search inflection cases and near-miss safeguards."""
import unittest
from chat_search import matches,matching_excerpt,term_matches


class SearchInflectionsTests(unittest.TestCase):
    def test_russian_cases_match_without_changing_other_words(self):
        pairs=[('смету','смета'),('смета','смету'),('сумму','сумма'),('сумма','сумму'),
               ('оплату','оплата'),('заявку','заявка'),('таблицу','таблица'),('книгу','книга'),
               ('школу','школа'),('машину','машина'),('бумагу','бумага'),('службу','служба'),
               ('папку','папка'),('форму','форма'),('метку','метка'),('группу','группа'),
               ('фирму','фирма'),('ветку','ветка'),('норму','норма'),('плату','плата')]
        for query,content in pairs:
            with self.subTest(query=query,content=content):
                self.assertTrue(matches(query,content));self.assertTrue(matching_excerpt(query,content))

    def test_near_misses_and_numbers_are_not_combined(self):
        pairs=[('смета','смесь'),('смета','метка'),('сумму','сумка'),('книгу','клику'),
               ('10000','10001'),('ab123','ab124'),('смета','нет подходящего слова')]
        for query,content in pairs:
            with self.subTest(query=query,content=content):self.assertFalse(matches(query,content))

    def test_multiple_query_terms_all_required(self):
        self.assertTrue(matches('смету кабеля','Смета кабель'))
        self.assertFalse(matches('смету кабеля','Смета бумаги'))

    def test_no_empty_query(self):self.assertFalse(matches('и на о','Смета'))


if __name__=='__main__':unittest.main()

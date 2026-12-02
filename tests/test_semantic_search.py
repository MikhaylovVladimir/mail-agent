import io,json,os,unittest,urllib.error
from types import SimpleNamespace
from unittest.mock import Mock,patch
from semantic_search import similar_messages

def mail(subject):return SimpleNamespace(subject=subject,text='',attachments=[])
def response(vectors):
    return io.BytesIO(json.dumps({'data':[{'index':i,'embedding':v} for i,v in enumerate(vectors)]}).encode())

class SemanticSearchTests(unittest.TestCase):
    def test_twenty_workplace_questions_return_suggested_source(self):
        cases=[('кто прислал оплату бумаги','счёт на бумагу'),('найди бумажный счёт','счёт на бумагу'),
               ('где закупка','заказ канцелярии'),('когда привезут технику','доставка оборудования'),
               ('пришли договор','контракт поставки'),('соглашение с поставщиком','договор'),
               ('когда встречаемся','совещание во вторник'),('перенос совещания','изменение встречи'),
               ('остатки на складе','отчёт по складу'),('что там по инвентаризации','остатки'),
               ('найди вакансию','приглашение на собеседование'),('есть что по работе','вакансия инженера'),
               ('код для входа','уведомление безопасности'),('кто входил в аккаунт','новый вход'),
               ('мой отпуск','заявление на отпуск'),('заявка на отгул','отпуск в августе'),
               ('покажи семинар','обучение бухгалтеров'),('куда идти учиться','семинар'),
               ('что с ремонтом','ремонт принтера'),('принтер по гарантии','гарантийный ремонт')]
        for query,title in cases:
            with self.subTest(query=query),patch('semantic_search.urllib.request.build_opener') as opener:
                opener.return_value.open.return_value=response([[1,0],[1,0],[0,1]])
                matches,partial=similar_messages('http://127.0.0.1:22227/v1',query,[mail(title),mail('другое')])
                self.assertEqual(matches[0][0].subject,title);self.assertFalse(partial)
    def test_ambiguous_vectors_return_both_for_user_review(self):
        with patch('semantic_search.urllib.request.build_opener') as opener:
            opener.return_value.open.return_value=response([[1,0],[1,0],[1,0]])
            matches,_=similar_messages('http://localhost:1234/v1','договор',[mail('один'),mail('два')])
        self.assertEqual([m.subject for m,_ in matches],['один','два'])
    def test_unsupported_external_host_rejected(self):
        with self.assertRaises(ValueError):similar_messages('https://example.com/v1','запрос',[mail('тест')])
    def test_invalid_vector_response_rejected(self):
        with patch('semantic_search.urllib.request.build_opener') as opener:
            opener.return_value.open.return_value=response([[1,0],[1]])
            with self.assertRaises(ValueError):similar_messages('http://localhost:1234/v1','запрос',[mail('тест')])
    def test_partial_scope_reported(self):
        with patch('semantic_search.urllib.request.build_opener') as opener:
            opener.return_value.open.return_value=response([[1,0]]+[[1,0]]+[[0,1]]*49)
            _,partial=similar_messages('http://localhost:1234/v1','запрос',[mail(str(n)) for n in range(51)])
        self.assertTrue(partial)
    def test_missing_default_bge_falls_back_to_nomic_with_correct_prefixes(self):
        missing=urllib.error.HTTPError('http://localhost',404,'missing',{},None)
        with patch.dict(os.environ,{},clear=True),patch('semantic_search.urllib.request.build_opener') as opener:
            opener.return_value.open.side_effect=[missing,response([[1,0],[1,0]])]
            matches,_=similar_messages('http://localhost:1234/v1','оплата',[mail('счёт')])
            requests=[call.args[0] for call in opener.return_value.open.call_args_list]
            first,second=[json.loads(request.data) for request in requests]
        self.assertTrue(matches)
        self.assertIn('bge-m3',first['model'])
        self.assertIn('nomic',second['model'])
        self.assertTrue(second['input'][0].startswith('search_query: '))
    def test_explicit_model_does_not_silently_switch(self):
        missing=urllib.error.HTTPError('http://localhost',404,'missing',{},None)
        with patch('semantic_search.urllib.request.build_opener') as opener:
            opener.return_value.open.side_effect=missing
            with self.assertRaises(urllib.error.HTTPError):
                similar_messages('http://localhost:1234/v1','оплата',[mail('счёт')],embedding_model='my-model')
            self.assertEqual(opener.return_value.open.call_count,1)
    def test_nomic_ambiguous_match_is_not_selected(self):
        with patch('semantic_search.urllib.request.build_opener') as opener:
            opener.return_value.open.return_value=response([[1,0],[1,0],[1,0]])
            matches,_=similar_messages('http://localhost:1234/v1','договор',[mail('один'),mail('два')],embedding_model='text-embedding-nomic-embed-text-v1.5')
        self.assertEqual(matches,[])
    def test_http_server_failure_does_not_silently_switch(self):
        failure=urllib.error.HTTPError('http://localhost',500,'failed',{},None)
        with patch.dict(os.environ,{},clear=True),patch('semantic_search.urllib.request.build_opener') as opener:
            opener.return_value.open.side_effect=failure
            with self.assertRaises(urllib.error.HTTPError):
                similar_messages('http://localhost:1234/v1','оплата',[mail('счёт')])
            self.assertEqual(opener.return_value.open.call_count,1)
    def test_candidates_below_threshold_never_returned(self):
        with patch.dict(os.environ,{},clear=True),patch('semantic_search.urllib.request.build_opener') as opener:
            opener.return_value.open.return_value=response([[1,0],[0.4,0.9165]])
            matches,_=similar_messages('http://localhost:1234/v1','найди что-то',[mail('другое')])
        self.assertFalse(matches)
    def test_borderline_bge_match_is_returned_for_review(self):
        with patch.dict(os.environ,{},clear=True),patch('semantic_search.urllib.request.build_opener') as opener:
            opener.return_value.open.return_value=response([[1,0],[.59,(1-.59**2)**.5],[0,1]])
            matches,_=similar_messages('http://localhost:1234/v1','кто прислал бумагу',[mail('счёт'),mail('другое')])
        self.assertEqual(len(matches),1)
        self.assertGreaterEqual(matches[0][1],.58)
    def test_too_weak_bge_match_is_not_returned(self):
        with patch.dict(os.environ,{},clear=True),patch('semantic_search.urllib.request.build_opener') as opener:
            opener.return_value.open.return_value=response([[1,0],[.57,(1-.57**2)**.5]])
            matches,_=similar_messages('http://localhost:1234/v1','неизвестно',[mail('другое')])
        self.assertFalse(matches)
    def test_extracted_attachment_text_is_bounded_and_sent_to_local_embedder(self):
        message=mail('сопроводительное письмо');message.id='one'
        with patch.dict(os.environ,{},clear=True),patch('semantic_search.urllib.request.build_opener') as opener:
            opener.return_value.open.return_value=response([[1,0],[1,0]])
            similar_messages('http://localhost:1234/v1','оплата',[message],attachment_texts={'one':'содержание документа '+('х'*2000)})
            body=json.loads(opener.return_value.open.call_args.args[0].data)
        self.assertIn('содержание документа',body['input'][1])
        self.assertNotIn('х'*1201,body['input'][1])

if __name__=='__main__':unittest.main()

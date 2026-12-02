import unittest
from attachment_selection import explicit_attachment_request

class AttachmentIntentTests(unittest.TestCase):
    def test_twenty_attached_forms_are_treated_as_attachment_requests(self):
        nouns=['счётом','файлом','отчётом','договором','накладной','документом','фотографией','картинкой','актом','таблицей']
        for adjective in ('приложенным','прикреплённым'):
            for noun in nouns:
                request=f'Составь письмо коллеге с {adjective} {noun}'
                with self.subTest(request=request):self.assertTrue(explicit_attachment_request(request))
    def test_twenty_negative_forms_do_not_request_attachment(self):
        nouns=['счёта','файла','отчёта','договора','накладной','документа','фотографии','картинки','акта','таблицы']
        for adjective in ('приложенного','прикреплённого'):
            for noun in nouns:
                request=f'Составь письмо без {adjective} {noun}'
                with self.subTest(request=request):self.assertFalse(explicit_attachment_request(request))
    def test_request_attachment_with_everyday_phrasing(self):
        requests=[
            'Напиши Оле и приложи счёт', 'Прикрепи пожалуйста отчёт', 'вложи договор в письмо',
            'сообщи Ивану с файлом', 'отправь коллеге с документом', 'письмо с вложением',
            'напиши с отчётом', 'во вложении будет договор', 'файл во вложении',
            'отправь письмо с картинкой', 'напиши с фото', 'Please attach the report',
            'send the attachment', 'document is attached', 'enclose the invoice',
            'приложите договор', 'прикрепите отчет', 'вложите файл',
        ]
        for request in requests:
            with self.subTest(request=request):self.assertTrue(explicit_attachment_request(request))
    def test_no_attachment_requested(self):
        requests=[
            'Напиши что документы готовы', 'Сообщи что файл получил', 'Счёт оплачен',
            'Напомни про договор', 'Файл был вчера отправлен', 'Документы проверены',
            'Пожалуйста, уточни дату', 'Отчёт готов', 'Поставщик прислал договор',
            'Поблагодари за прикреплённые документы', 'Write that the documents are ready',
            'Письмо без вложений', 'Напиши без файла', 'не прикрепляй отчёт',
            'не приложи файл', 'Не прилагайте файлы', 'Сообщи что вложение получил',
            'фото готово', 'Коллега ждёт документ', 'Скажи что завтра встреча',
        ]
        for request in requests:
            with self.subTest(request=request):self.assertFalse(explicit_attachment_request(request))

if __name__=='__main__':unittest.main()

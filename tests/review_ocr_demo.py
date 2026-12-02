"""Save a synthetic OCR example and its actual output for a person to review."""
import html
import os
import sys
import time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from tests.test_documents import sample_image
from document_reader import LocalOCR,read_image

out=Path(os.environ.get('MAIL_OCR_REVIEW_DIR',str(Path(__file__).resolve().parents[1]/'private'/'ocr_review')))
out.mkdir(parents=True,exist_ok=True)
image_path=out/'образец_OCR.png'
with sample_image() as image:image.save(image_path)
endpoint=os.environ.get('MAIL_REVIEW_ENDPOINT','http://127.0.0.1:22227/v1')
model=os.environ.get('MAIL_REVIEW_MODEL','qwen3.5-9b')
started=time.monotonic()
try:text,status=read_image(image_path,LocalOCR(endpoint,model))
except Exception as error:text='';status='Ошибка: '+type(error).__name__+'; '+str(error)
seconds=time.monotonic()-started
page='''<!doctype html><html lang="ru"><meta charset="utf-8"><title>Проверка OCR</title><style>body{font:16px/1.5 Arial;max-width:950px;margin:2em auto;padding:0 1em}img{max-width:100%;border:1px solid #bbb}pre{white-space:pre-wrap;background:#f2f4f6;padding:1em;font:16px Arial}</style><h1>Проверка распознавания текста</h1><p>Полностью вымышленное изображение. Сравните текст на картинке с ответом модели; автоматической оценки качества здесь нет.</p><img src="образец_OCR.png" alt="Синтетический образец"><h2>Ожидалось</h2><pre>Отчёт за сентябрь
Invoice 123456
Сумма: 7500 рублей</pre><h2>Ответ OCR</h2><pre>'''+html.escape(text)+'''</pre><p>Статус: '''+html.escape(status)+'''; время: '''+f'{seconds:.2f}'+''' с. Модель: '''+html.escape(model)+'''. Состояние Thinking автоматически не проверялось.</p><p>Этот простой образец не подтверждает качество сложных сканов и не заменяет проверку файла Солодухина.</p></html>'''
(out/'отчёт_OCR.html').write_text(page,encoding='utf-8')
print('OCR_REVIEW_CREATED')

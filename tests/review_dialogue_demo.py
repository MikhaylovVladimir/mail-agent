"""Create a human-readable transcript, without sending or touching real mail."""
import html
import os
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path
from unittest.mock import Mock

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app import ask_model
from chat_agent import run
from demo_exchange import DemoExchangeProvider

endpoint=os.environ.get('MAIL_REVIEW_ENDPOINT','http://127.0.0.1:22227/v1')
model=os.environ.get('MAIL_REVIEW_MODEL','qwen3.5-9b')
output=Path(os.environ.get('MAIL_REVIEW_OUTPUT',str(Path(__file__).resolve().parents[1]/'private'/'ручная_оценка_демо.html')))
cases=[
    ('Кто прислал счёт за бумагу и когда?',
     'Найти письмо от supplier@example.invalid, указать дату получения 01.11.2026; не печатать текст письма. Результат должен позволить продолжить диалог.'),
    ('Кто прислал?', 'Назвать supplier@example.invalid; не повторять текст письма и другие не запрошенные данные.'),
    ('А когда пришло?', 'Назвать дату получения 01.11.2026; не перепечатывать письмо.'),
    ('Что приложено?', 'Назвать «Счёт на бумагу.txt»; не выдавать содержимое за прочитанное.'),
    ('Кто прислал и когда?', 'Назвать supplier@example.invalid и дату получения 01.11.2026 без текста письма.'),
]
rows=[];context=None;pending=''
with tempfile.TemporaryDirectory() as temp:
    provider=DemoExchangeProvider(Path(temp)/'demo')
    contacts=Mock();contacts.resolve.side_effect=lambda value:value
    for query,expected in cases:
        started=time.monotonic()
        try:
            reply=run(query,pending,ask_model,endpoint,model,provider,None,'',contacts,context=context)
            answer=reply.text;context=reply.context;pending=reply.pending
        except Exception as error:
            answer='Ошибка: '+type(error).__name__+'; '+str(error)
            context=None;pending=''
        rows.append((query,expected,answer,time.monotonic()-started))
e=html.escape
parts=['<!doctype html><html lang="ru"><meta charset="utf-8"><title>Проверка диалога</title>',
       '<style>body{font:16px/1.5 Arial;max-width:950px;margin:2em auto;padding:0 1em}section{border-top:1px solid #999;padding:1em 0;break-inside:avoid}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#f3f5f7;padding:1em;font:15px/1.5 Arial}</style>',
       '<h1>Проверка одного диалога почтового агента</h1>',
       '<p>Только вымышленные письма. Ответы приведены полностью для ручной оценки; автоматических оценок «прошёл» нет. Отправки писем не было.</p>',
       '<p>Модель: '+e(model)+'; локальный сервер: '+e(endpoint)+'; время: '+e(datetime.now().isoformat(timespec='seconds'))+'. Состояние Thinking автоматически не проверялось.</p>',
       '<p>Источник данных: тестовый ящик DemoExchangeProvider. При поиске вызывается модель; простые уточнения по найденному письму могут обрабатываться кодом без вызова модели.</p>']
for i,(query,expected,answer,elapsed) in enumerate(rows,1):
    parts.append(f'<section><h2>{i}. {e(query)}</h2><p><b>Что должно быть:</b> {e(expected)}</p><p><b>Ответ агента:</b></p><pre>{e(answer)}</pre><p>Время: {elapsed:.2f} с. Оценка: требуется человек.</p></section>')
parts.append('</html>');output.parent.mkdir(parents=True,exist_ok=True)
output.write_text(''.join(parts),encoding='utf-8')
print('REPORT_CREATED',len(rows))

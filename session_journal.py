"""Local transcript of messages displayed in a chat session."""
import html
import json
import os
import uuid
from datetime import datetime
from pathlib import Path

class SessionJournal:
    def __init__(self, base):
        root=Path(base)
        root.mkdir(parents=True,exist_ok=True)
        name=datetime.now().strftime('%Y-%m-%d_%H-%M-%S')+'_'+uuid.uuid4().hex[:8]
        self.folder=root/name
        self.folder.mkdir(exist_ok=False)
        self.events=self.folder/'LOCAL_PRIVATE_диалог.jsonl'
        self.view=self.folder/'LOCAL_PRIVATE_диалог.html'

    def append(self, role, text, model='', endpoint=''):
        event={'time':datetime.now().astimezone().isoformat(timespec='seconds'),
               'role':str(role),'text':str(text),'model':str(model),'endpoint':str(endpoint)}
        with self.events.open('a',encoding='utf-8',newline='\n') as f:
            f.write(json.dumps(event,ensure_ascii=False)+'\n')
            f.flush()
        self.render()

    def render(self):
        rows=[]
        with self.events.open(encoding='utf-8') as f:
            for line in f:
                if line.strip():rows.append(json.loads(line))
        page=['<!doctype html><html lang="ru"><meta charset="utf-8">',
              '<title>Журнал диалога с почтовым агентом</title>',
              '<style>body{font:16px/1.5 Arial,sans-serif;max-width:950px;margin:2em auto;padding:0 1em;color:#20242a}'
              'section{border-top:1px solid #999;padding:1em 0;break-inside:avoid}'
              'pre{white-space:pre-wrap;overflow-wrap:anywhere;font:15px/1.5 Arial,sans-serif;background:#f4f6f8;padding:.8em}'
              'small{color:#555}@media print{body{max-width:none}pre{background:none}}</style>',
              '<h1>Журнал диалога с почтовым агентом</h1>',
              '<p>Локальный файл может содержать личные данные и письма. Реплики записаны так, как показаны в чате. '
              'Настройка Thinking здесь автоматически не проверяется. Журнал не является оценкой правильности.</p>']
        for i,row in enumerate(rows,1):
            e=lambda value:html.escape(str(value))
            page.append('<section><b>'+str(i)+'. '+e(row['role'])+'</b> <small>'+e(row['time'])+
                '; модель: '+e(row['model'])+'; сервер: '+e(row['endpoint'])+'</small><pre>'+e(row['text'])+'</pre></section>')
        page.append('</html>')
        temporary=self.folder/('journal_'+uuid.uuid4().hex+'.tmp')
        try:
            temporary.write_text(''.join(page),encoding='utf-8')
            os.replace(temporary,self.view)
        finally:
            if temporary.exists():temporary.unlink()

"""Browser-accessible synthetic-only container smoke demo. No real mailbox or sending."""
import json,os,urllib.request,urllib.parse
from pathlib import Path
from fastapi import FastAPI,HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel,Field
from chat_agent import run
from contacts import Contacts
from demo_exchange import DemoExchangeProvider

app=FastAPI(title='Почтовый агент — контейнерное демо')
root=Path('/data');root.mkdir(exist_ok=True)
provider=DemoExchangeProvider(root/'demo');contacts=Contacts(root/'contacts.db')
endpoint=os.getenv('MODEL_URL','http://host.docker.internal:1234/v1').rstrip('/')
model=os.getenv('MODEL_NAME','qwen3.5-9b')

def ask(endpoint,model,system,prompt):
    url=urllib.parse.urlsplit(endpoint)
    if url.scheme!='http' or url.hostname!='host.docker.internal': raise ValueError('Разрешён только LM Studio на хосте Docker Desktop.')
    body=json.dumps({'model':model,'temperature':0.2,'messages':[{'role':'system','content':system},{'role':'user','content':prompt}]}).encode()
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self,*args,**kwargs):return None
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
    with opener.open(urllib.request.Request(endpoint+'/chat/completions',data=body,headers={'Content-Type':'application/json'}),timeout=180) as response: result=json.load(response)
    choice=result['choices'][0]
    if choice.get('finish_reason')=='length': raise ValueError('Ответ модели обрезан.')
    return choice['message']['content']

class Query(BaseModel):
    message:str=Field(min_length=1,max_length=2000)
    pending:str=Field(default='',max_length=4000)

@app.get('/api/health')
def health():return {'status':'ok','mailbox':'synthetic','model':model}

@app.post('/api/chat')
def chat(query:Query):
    try:
        reply=run(query.message,query.pending,ask,endpoint,model,provider,None,'',contacts)
        if reply.action in ('draft','sort'):
            return {'text':'В контейнерном демо доступны просмотр, поиск и подсчёт синтетических писем. Черновики и сортировка здесь пока не подключены.','pending':''}
        return {'text':reply.text,'pending':reply.pending}
    except Exception as error: raise HTTPException(status_code=400,detail='Ошибка обработки: '+type(error).__name__)

@app.get('/',response_class=HTMLResponse)
def index():return '''<!doctype html><html lang="ru"><meta charset="utf-8"><title>Почтовый агент — демо</title><style>body{font:16px sans-serif;max-width:850px;margin:40px auto;padding:0 20px}#out{white-space:pre-wrap;border:1px solid #ccc;padding:16px;min-height:220px}input{width:75%;padding:10px}button{padding:10px}</style><h1>Почтовый агент</h1><p>Контейнерное демо с синтетическими письмами. Реальная почта и отправка недоступны.</p><div id="out"></div><p><input id="q" placeholder="Кто прислал счёт на бумагу?"><button onclick="send()">Спросить</button></p><script>let pending='';async function send(){let q=document.querySelector('#q'),o=document.querySelector('#out');let text=q.value;if(!text)return;q.value='';o.textContent+='Вы: '+text+'\\n';try{let r=await fetch('/api/chat',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({message:text,pending})});let data=await r.json();pending=data.pending||'';o.textContent+='Помощник: '+(data.text||data.detail)+'\\n\\n'}catch(e){o.textContent+='Ошибка соединения\\n'}}</script></html>'''

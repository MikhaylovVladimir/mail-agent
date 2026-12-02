"""Persistent synthetic mailbox. No network, real messages or real sending."""
import json
from pathlib import Path
from email.message import EmailMessage
from uuid import uuid4
from mail_provider import Mail,Attachment,changed_categories,eligible

class DemoExchangeProvider:
    kind='demo-exchange'
    mailbox='demo@example.invalid'
    readonly=False
    allow_send=True
    def __init__(self,root):
        self.root=Path(root);self.root.mkdir(parents=True,exist_ok=True)
        self.path=self.root/'state.json'
        self.state=json.loads(self.path.read_text(encoding='utf-8')) if self.path.exists() else {}
        self.messages={
            'demo-1':Mail('demo-1','supplier@example.invalid','Счёт за поставку бумаги',
                'Добрый день! Направляем счёт за поставку бумаги. Сумма 4200 рублей.',
                '2026-11-01',attachments=[Attachment('invoice','Счёт на бумагу.txt',78)]),
            'demo-2':Mail('demo-2','security@example.invalid','Новый вход в учётную запись',
                'Зафиксирован новый вход. Если это были не вы, обратитесь к администратору.', '2026-11-02'),
            'demo-3':Mail('demo-3','events@example.invalid','Приглашение на вебинар',
                'Приглашаем на вебинар по учёту документов 12 ноября.', '2026-11-03'),
        }
    def collect(self,limit,reprocess,all_mail,stop,progress):
        result=[]
        for message_id in reversed(self.messages):
            if stop.is_set(): break
            if eligible(self.get(message_id).categories,reprocess): result.append(message_id)
            if not all_mail and len(result)>=limit: break
        return result
    def get(self,message_id):
        from dataclasses import replace
        return replace(self.messages[message_id],categories=list(self.state.get(message_id,[])))
    def download(self,message_id,attachment_id):
        if message_id!='demo-1' or attachment_id!='invoice': raise ValueError('Нет вложения')
        return 'Счёт на оплату бумаги\nКоличество: 10 пачек\nСумма: 4200 рублей\n'.encode('utf-8')
    def classify(self,message_id,category):
        self.state[message_id]=changed_categories(self.get(message_id).categories,category)
        temporary=self.path.with_suffix('.tmp')
        temporary.write_text(json.dumps(self.state,ensure_ascii=False,indent=2),encoding='utf-8')
        temporary.replace(self.path)
    def style_samples(self,recipient): return []
    def send(self,recipient,subject,body,files):
        message=EmailMessage();message['To']=recipient;message['Subject']=subject;message.set_content(body)
        for name,data in files: message.add_attachment(data,maintype='application',subtype='octet-stream',filename=name)
        outbox=self.root/'outbox';outbox.mkdir(exist_ok=True)
        path=outbox/(str(uuid4())+'.eml');path.write_bytes(message.as_bytes())
        return str(path)

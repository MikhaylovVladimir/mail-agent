"""On-premises EWS adapter. Live company integration has not been verified."""
from dataclasses import dataclass
from email.parser import BytesParser
from email import policy
from html.parser import HTMLParser
from urllib.parse import urlsplit
import os
from pathlib import Path
from mail_provider import Mail, Attachment, changed_categories, eligible, MAX_ATTACHMENT_BYTES

@dataclass(frozen=True)
class ExchangeSettings:
    endpoint: str
    mailbox: str
    username: str
    readonly: bool = True
    allow_send: bool = False
    ca_bundle: str = ''

    def validate(self):
        from contacts import valid_email
        parsed=urlsplit(self.endpoint)
        if (parsed.scheme!='https' or not parsed.hostname or parsed.username or parsed.password
                or parsed.query or parsed.fragment or not parsed.path.lower().endswith('/ews/exchange.asmx')):
            raise ValueError('Укажите HTTPS-адрес EWS вида https://mail.company.ru/EWS/Exchange.asmx без логина в URL.')
        if not valid_email(self.mailbox) or not self.username.strip():
            raise ValueError('Укажите один почтовый ящик и доменный логин Exchange.')
        if self.ca_bundle and not Path(self.ca_bundle).is_file():
            raise ValueError('Не найден файл доверенного сертификата CA.')

class TextHTML(HTMLParser):
    def __init__(self):
        super().__init__(); self.output=[]; self.hidden=0
    def handle_starttag(self,tag,attrs):
        if tag in ('script','style'): self.hidden+=1
        if tag in ('br','p','div','tr','li'): self.output.append('\n')
    def handle_endtag(self,tag):
        if tag in ('script','style'): self.hidden=max(0,self.hidden-1)
    def handle_data(self,data):
        if not self.hidden: self.output.append(data)

def plain_body(item):
    raw=getattr(item,'mime_content',None)
    if raw:
        message=BytesParser(policy=policy.default).parsebytes(bytes(raw))
        body=message.get_body(preferencelist=('plain','html'))
        if body:
            text=body.get_content()
            if body.get_content_subtype()=='plain': return text[:12000]
            parser=TextHTML(); parser.feed(text); return ''.join(parser.output)[:12000]
    body=getattr(item,'text_body',None)
    if body: return str(body)[:12000]
    value=str(getattr(item,'body','') or '')
    parser=TextHTML(); parser.feed(value)
    return ''.join(parser.output)[:12000]

class ExchangeProvider:
    kind='exchange'
    def __init__(self,account,settings):
        self.account=account; self.settings=settings
        self.mailbox=settings.mailbox; self.readonly=settings.readonly; self.allow_send=settings.allow_send

    @classmethod
    def connect(cls,settings,password):
        settings.validate()
        if not password: raise ValueError('Введите пароль Exchange. Пароль не сохраняется в настройках.')
        from exchangelib import Account, Configuration, Credentials, DELEGATE, NTLM
        from exchangelib.protocol import BaseProtocol
        BaseProtocol.TIMEOUT=30
        # Explicit EWS endpoint: no public autodiscover, no Microsoft cloud OAuth.
        # requests uses these env settings for internal CA and bypassing proxies.
        host=urlsplit(settings.endpoint).hostname
        current=os.getenv('NO_PROXY','')
        if host not in current.split(','): os.environ['NO_PROXY']=','.join(filter(None,[current,host]))
        if settings.ca_bundle: os.environ['REQUESTS_CA_BUNDLE']=str(Path(settings.ca_bundle).resolve())
        config=Configuration(service_endpoint=settings.endpoint,
            credentials=Credentials(username=settings.username,password=password),auth_type=NTLM)
        account=Account(primary_smtp_address=settings.mailbox,config=config,autodiscover=False,access_type=DELEGATE)
        # A read request verifies access; it does not change any mail.
        list(account.inbox.all().only('subject')[:1])
        return cls(account,settings)

    def collect(self,limit,reprocess,all_mail,stop,progress):
        # Snapshot IDs before any category mutations; no skipped offset pages.
        query=self.account.inbox.all().only('categories','is_draft').order_by('-datetime_received')
        result=[];seen=set()
        for item in query:
            if stop.is_set(): break
            if item.id in seen or item.is_draft or not eligible(item.categories or [],reprocess): continue
            seen.add(item.id);result.append(item.id)
            if len(result)%100==0: progress(f'Собрано входящих Exchange: {len(result)}')
            if not all_mail and len(result)>=limit: break
        return result

    def _item(self,message_id):
        # GetItem by ID is mailbox-wide even when called through inbox.get().
        # Independently verify the parent folder before exposing or mutating mail.
        item=self.account.inbox.all().only('parent_folder_id','subject','sender','text_body','body',
            'datetime_received','categories','attachments','is_draft').get(id=message_id)
        if not item.parent_folder_id or item.parent_folder_id.id!=self.account.inbox.id:
            raise ValueError('Письмо больше не находится во входящих. Повторите сбор списка.')
        return item

    def get(self,message_id):
        from exchangelib import FileAttachment
        from signature_assets import exchange_attachments
        item=self._item(message_id)
        files=exchange_attachments(item,FileAttachment)
        sender=getattr(item,'sender',None)
        return Mail(item.id,getattr(sender,'email_address','') or '',item.subject or '',plain_body(item),
            str(item.datetime_received or ''),list(item.categories or []),files,bool(item.is_draft))

    def download(self,message_id,attachment_id):
        from exchangelib import FileAttachment
        item=self._item(message_id)
        for attachment in item.attachments or []:
            if isinstance(attachment,FileAttachment) and attachment.attachment_id.id==attachment_id:
                if attachment.size and attachment.size>MAX_ATTACHMENT_BYTES:
                    raise ValueError('Вложение больше 20 МБ; письмо не помечено обработанным.')
                with attachment.fp as stream:
                    data=stream.read(MAX_ATTACHMENT_BYTES+1)
                if len(data)>MAX_ATTACHMENT_BYTES: raise ValueError('Вложение больше 20 МБ.')
                return data
        raise ValueError('Вложение отсутствует или письмо изменилось.')

    def classify(self,message_id,category):
        if self.readonly: raise PermissionError('Exchange подключён только для чтения.')
        item=self._item(message_id)
        item.categories=changed_categories(item.categories or [],category)
        item.save(update_fields=['categories'])

    def style_samples(self,recipient):
        from contacts import valid_email
        from style_history import clean_example
        if not valid_email(recipient): raise ValueError('Нужен подтверждённый email.')
        samples=[]
        # Bound the scan independently of mailbox size; verify exact recipients.
        for item in self.account.sent.all().only('to_recipients','text_body','body').order_by('-datetime_sent')[:100]:
            addresses={r.email_address.casefold() for r in item.to_recipients or [] if r.email_address}
            if recipient.casefold() not in addresses: continue
            value=clean_example(plain_body(item))
            if value: samples.append(value)
            if len(samples)>=5: break
        return samples

    def send(self,recipient,subject,body,files):
        if self.readonly or not self.allow_send: raise PermissionError('Отправка Exchange не разрешена в настройках.')
        from contacts import valid_email
        if not valid_email(recipient) or '\r' in subject or '\n' in subject: raise ValueError('Неверный адрес или тема.')
        if sum(len(content) for _,content in files)>18*1024*1024: raise ValueError('Лимит вложений 18 МБ.')
        from exchangelib import Message,Mailbox,FileAttachment
        message=Message(account=self.account,folder=self.account.sent,subject=subject,body=body,
            to_recipients=[Mailbox(email_address=recipient)])
        for name,content in files: message.attach(FileAttachment(name=name,content=content))
        try:
            message.send_and_save()
        except Exception:
            raise RuntimeError('Результат отправки Exchange не подтверждён. Проверьте «Отправленные»; автоматически повторять отправку нельзя.') from None
        return 'sent'

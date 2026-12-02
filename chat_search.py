"""Read-only, bounded mailbox search. Mail and attachments are untrusted data."""
import base64
import json
import random
import re
import tempfile
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from email.message import Message
from email.utils import parseaddr
from pathlib import Path
from catalog import extract_text
from exchange_provider import plain_body
from mail_provider import Attachment, Mail, MAX_ATTACHMENT_BYTES

LIMIT = 500
SCAN_ATTACHMENT_LIMIT = 80
SUPPORTED = {'.txt','.csv','.md','.log','.pdf','.docx','.xlsx','.png','.jpg','.jpeg','.webp','.bmp','.tif','.tiff'}
OCR_PAGE_LIMIT=3

def make_ocr(endpoint,model):
    from document_reader import LocalOCR
    try:return LocalOCR(endpoint,model)
    except ValueError:return None
STOP = {'кто','мне','меня','мои','когда','письмо','письма','писем','письме','письмах','пожалуйста','найди','найти','найдите','прислал','прислала','отправил','отправила','информацию','информация','содержит','файл','файлы','вложение','вложения','этот','который','было','что','как','про','для','the','and'}

@dataclass
class Scan:
    messages: list[Mail] = field(default_factory=list)
    complete: bool = True
    warnings: list[str] = field(default_factory=list)
    scope: str = ''
    content_warnings: list[str] = field(default_factory=list)

def _gmail_parts(payload):
    yield payload
    for part in payload.get('parts',[]): yield from _gmail_parts(part)

class GmailScanStopped(Exception):
    """The user stopped scanning during a quota wait."""


def gmail_read(request, stop=None, max_retries=7):
    """Retry only Gmail throttling; never retry permission errors or writes."""
    from googleapiclient.errors import HttpError
    for attempt in range(max_retries+1):
        if stop and stop.is_set(): raise GmailScanStopped()
        try:
            return request.execute()
        except HttpError as error:
            status=getattr(error.resp,'status',None)
            try:
                payload=json.loads(error.content.decode('utf-8'))
                errors=payload.get('error',{}).get('errors',[])
                reasons={item.get('reason') for item in errors if isinstance(item,dict)}
            except (ValueError,TypeError,AttributeError):
                reasons=set()
            limited=(status==429 or (status==403 and bool(reasons & {'rateLimitExceeded','userRateLimitExceeded'})))
            if not limited: raise
            if attempt==max_retries:
                raise RuntimeError('Gmail временно ограничил число запросов. Подождите несколько минут и повторите запрос; поиск может занять время.') from None
            delay=min(60,2**attempt+random.uniform(0,1))
            if stop:
                if stop.wait(delay): raise GmailScanStopped()
            else: time.sleep(delay)

class GmailSearch:
    def __init__(self,gmail,mailbox,cache_root=None):
        self.gmail=gmail;self.cache_root=cache_root
        self.api=gmail.users().messages(); self.mailbox=mailbox; self.kind='gmail';self.inline={}
    def scan(self,limit=LIMIT,stop=None,progress=None):
        result=Scan(scope='основной ящик Gmail, все доступные папки кроме спама и корзины')
        indexed=None
        if self.cache_root is not None and self.mailbox and limit==LIMIT:
            from gmail_local_index import scan as scan_index
            try:raws,complete,notes=scan_index(self.gmail,self.mailbox,self.cache_root,limit,gmail_read,stop,progress)
            except GmailScanStopped:
                result.complete=False;result.warnings.append('Сканирование остановлено пользователем.');return result
            indexed={raw['id']:raw for raw in raws}
            result.complete=complete;result.warnings.extend(notes)
            result.scope+='; локальный индекс и синхронизация Gmail'
        token=None; seen=set(); pages=set()
        while True:
            args={'userId':'me','q':'-in:spam -in:trash','maxResults':min(100,limit+1)}
            if token: args['pageToken']=token
            try: page=({'messages':[{'id':key} for key in indexed]} if indexed is not None
                       else gmail_read(self.api.list(**args),stop))
            except GmailScanStopped:
                result.complete=False;result.warnings.append('Сканирование остановлено пользователем.');return result
            for ref in page.get('messages',[]):
                if stop and stop.is_set():
                    result.complete=False;result.warnings.append('Сканирование остановлено пользователем.');return result
                if ref['id'] in seen: continue
                if len(result.messages)>=limit:
                    result.complete=False;result.warnings.append(f'Достигнут предел {limit} писем.');return result
                seen.add(ref['id'])
                try: raw=(indexed[ref['id']] if indexed is not None
                          else gmail_read(self.api.get(userId='me',id=ref['id'],format='full'),stop))
                except GmailScanStopped:
                    result.complete=False;result.warnings.append('Сканирование остановлено пользователем.');return result
                if set(raw.get('labelIds',[])) & {'SPAM','TRASH'}: continue
                payload=raw.get('payload',{}); headers={h['name'].lower():h['value'] for h in payload.get('headers',[])}
                text=[];html=[];attachments=[]
                for part in _gmail_parts(payload):
                    body=part.get('body',{}); name=part.get('filename','')
                    if name and body.get('attachmentId'):
                        attachments.append(Attachment(body['attachmentId'],name,body.get('size',0)))
                    elif name and body.get('data'):
                        import hashlib
                        key='inline:'+hashlib.sha256((raw['id']+'\0'+str(part.get('partId',''))+'\0'+name).encode()).hexdigest()
                        self.inline[key]=body['data']
                        attachments.append(Attachment(key,name,body.get('size',0)))
                    elif not name and part.get('mimeType') in ('text/plain','text/html') and body.get('data'):
                        data=base64.urlsafe_b64decode(body['data']+'='*(-len(body['data'])%4))
                        meta=Message();meta['Content-Type']=next((h['value'] for h in part.get('headers',[]) if h['name'].lower()=='content-type'),'text/plain; charset=utf-8')
                        try: decoded=data.decode(meta.get_content_charset() or 'utf-8',errors='replace')
                        except LookupError: decoded=data.decode('utf-8',errors='replace')
                        (text if part.get('mimeType')=='text/plain' else html).append(decoded)
                if not text and html:
                    from exchange_provider import TextHTML
                    parser=TextHTML();parser.feed('\n'.join(html));text=[''.join(parser.output)]
                full_text='\n'.join(text)
                if len(full_text)>12000 and 'Текст некоторых писем ограничен 12000 символами.' not in result.content_warnings:
                    result.content_warnings.append('Текст некоторых писем ограничен 12000 символами.')
                if 'DRAFT' not in raw.get('labelIds',[]) and '@' not in parseaddr(headers.get('from',''))[1]:
                    result.complete=False
                    if 'Не удалось определить адрес отправителя некоторых писем.' not in result.warnings:
                        result.warnings.append('Не удалось определить адрес отправителя некоторых писем.')
                try:
                    received=datetime.fromtimestamp(int(raw['internalDate'])/1000,tz=timezone.utc).isoformat()
                except (KeyError,ValueError,TypeError,OverflowError,OSError): received=''
                result.messages.append(Mail(raw['id'],headers.get('from',''),headers.get('subject',''),
                    full_text[:12000] or raw.get('snippet',''),received,attachments=attachments,
                    excluded='DRAFT' in raw.get('labelIds',[]),folder=', '.join(raw.get('labelIds',[]))))
                if progress and indexed is None: progress(len(result.messages))
            token=page.get('nextPageToken')
            if not token: return result
            if token in pages: raise RuntimeError('Gmail повторил токен страницы; поиск остановлен.')
            pages.add(token)
    def download(self,message_id,attachment_id):
        if attachment_id.startswith('inline:'):
            value=self.inline[attachment_id]
        else:
            payload=gmail_read(self.api.attachments().get(userId='me',messageId=message_id,id=attachment_id))
            value=payload['data']
        data=base64.urlsafe_b64decode(value+'='*(-len(value)%4))
        if len(data)>MAX_ATTACHMENT_BYTES: raise ValueError('Вложение больше 20 МБ')
        return data

class ExchangeSearch:
    def __init__(self,provider):
        self.provider=provider; self.account=provider.account; self.mailbox=provider.mailbox; self.kind='exchange'
        self.allowed={}
    def scan(self,limit=LIMIT,stop=None,progress=None):
        from exchangelib import FileAttachment
        from signature_assets import exchange_attachments
        result=Scan(scope='основной ящик Exchange, почтовые папки кроме спама и корзины; архивные и общие ящики не включены')
        # Fail closed if either excluded folder cannot be identified.
        excluded={self.account.trash.id,self.account.junk.id}
        folders=[f for f in self.account.msg_folder_root.walk() if getattr(f,'folder_class',None) and
                 str(f.folder_class).casefold().startswith('ipf.note') and
                 not any(p.id in excluded for p in f.parts)]
        self.allowed={f.id:f for f in folders}
        seen=set()
        for folder in folders:
            try:
                items=folder.all().only('parent_folder_id','subject','sender','text_body','body',
                    'datetime_received','categories','attachments','is_draft').order_by('-datetime_received')
                for item in items:
                    if stop and stop.is_set():
                        result.complete=False;result.warnings.append('Сканирование остановлено пользователем.');return result
                    if item.id in seen: continue
                    if len(result.messages)>=limit:
                        result.complete=False;result.warnings.append(f'Достигнут предел {limit} писем.');return result
                    if not item.parent_folder_id or item.parent_folder_id.id!=folder.id:
                        result.complete=False;result.warnings.append('Письмо перемещено во время поиска.');continue
                    seen.add(item.id)
                    attachments=exchange_attachments(item,FileAttachment)
                    sender=getattr(item,'sender',None)
                    address=getattr(sender,'email_address','') or ''
                    name=' '.join(str(getattr(sender,'name','') or '').replace('<',' ').replace('>',' ').split())
                    label=f'{name} <{address}>' if name and address else address
                    if not item.is_draft and '@' not in address:
                        result.complete=False
                        if 'Не удалось определить SMTP-адрес отправителя некоторых писем Exchange.' not in result.warnings:
                            result.warnings.append('Не удалось определить SMTP-адрес отправителя некоторых писем Exchange.')
                    if len(str(getattr(item,'text_body','') or getattr(item,'body','') or ''))>12000 and 'Текст некоторых писем ограничен 12000 символами.' not in result.content_warnings:
                        result.content_warnings.append('Текст некоторых писем ограничен 12000 символами.')
                    result.messages.append(Mail(item.id,label,item.subject or '',
                        plain_body(item),str(item.datetime_received or ''),list(item.categories or []),attachments,
                        bool(item.is_draft),folder=getattr(folder,'absolute',folder.name)))
                    if progress: progress(len(result.messages))
            except Exception as error:
                result.complete=False; result.warnings.append(f'Папка «{folder.name}» недоступна ({type(error).__name__}).')
        return result
    def download(self,message_id,attachment_id):
        from exchangelib import FileAttachment
        # GetItem by ID can return an item from another folder. Re-check scope before downloading.
        items=list(self.account.fetch(ids=[(message_id,None)],only_fields=['parent_folder_id','attachments']))
        if len(items)!=1 or isinstance(items[0],Exception): raise ValueError('Письмо недоступно')
        item=items[0]
        if not item.parent_folder_id or item.parent_folder_id.id not in self.allowed:
            raise ValueError('Письмо перемещено за пределы области поиска')
        for attachment in item.attachments or []:
            if isinstance(attachment,FileAttachment) and attachment.attachment_id.id==attachment_id:
                if attachment.size and attachment.size>MAX_ATTACHMENT_BYTES: raise ValueError('Вложение больше 20 МБ')
                with attachment.fp as stream: data=stream.read(MAX_ATTACHMENT_BYTES+1)
                if len(data)>MAX_ATTACHMENT_BYTES: raise ValueError('Вложение больше 20 МБ')
                return data
        raise ValueError('Вложение не найдено')

class DemoSearch:
    def __init__(self,provider): self.provider=provider;self.mailbox=provider.mailbox;self.kind=provider.kind
    def scan(self,limit=LIMIT,stop=None,progress=None):
        from dataclasses import replace
        messages=[]
        for i in self.provider.messages:
            if stop and stop.is_set(): return Scan(messages,False,['Сканирование остановлено пользователем.'],'синтетический ящик')
            messages.append(replace(self.provider.get(i),folder='Входящие (демо)'))
            if progress: progress(len(messages))
        return Scan(messages[:limit],len(messages)<=limit,
            [] if len(messages)<=limit else [f'Достигнут предел {limit} писем.'],
            'синтетический ящик; все доступные папки кроме спама и корзины')
    def download(self,message_id,attachment_id): return self.provider.download(message_id,attachment_id)

def words(value):
    return [w for w in re.findall(r'[а-яa-z0-9]+',value.casefold().replace('ё','е'))
            if len(w)>=3 and w not in STOP]

def term_matches(needle,token,inside=False):
    """Existing prefix match plus a narrow Russian five-letter case ending."""
    prefix=needle[:min(5,len(needle))]
    if (prefix in token) if inside else token.startswith(prefix):return True
    vowels='аеёиоуыэюя'
    return (len(needle)==5 and len(token)==5 and needle.isalpha() and token.isalpha()
            and all('а'<=ch<='я' for ch in needle+token)
            and needle[:4]==token[:4] and needle[-1] in vowels and token[-1] in vowels)

def matches(query,text):
    query_words=words(query)
    haystack=words(text)
    if not query_words: return False
    # Prefix matching tolerates common Russian inflections without executing text as a query.
    return all(any(term_matches(w,h) for h in haystack) for w in query_words)

def attachment_text(adapter,mail,attachment,ocr=None):
    if attachment.size>MAX_ATTACHMENT_BYTES: raise ValueError('Вложение больше 20 МБ')
    suffix=Path(attachment.name).suffix.casefold()
    if suffix not in SUPPORTED: raise ValueError('Формат не поддерживается для поиска по содержимому')
    data=adapter.download(mail.id,attachment.id)
    with tempfile.TemporaryDirectory(prefix='mail-search-') as folder:
        path=Path(folder)/('file'+suffix);path.write_bytes(data)
        content,status=extract_text(path,ocr)
    if 'извлеч' not in status.casefold() and 'текст' not in status.casefold() and not (content and 'частично' in status.casefold()): raise ValueError(status)
    return content,status

def matching_excerpt(query,text,limit=240):
    """Return a bounded source fragment; matching words do not prove an answer."""
    if not matches(query,text): return ''
    clean=' '.join(str(text).split())
    terms=words(query)
    folded=clean.casefold().replace('ё','е')
    positions=[]
    for term in terms:
        found=next((item for item in re.finditer(r'[а-яa-z0-9]+',folded) if term_matches(term,item.group())),None)
        if found:positions.append(found.start())
    if not positions:return ''
    start=max(0,min(positions)-60)
    end=min(len(clean),start+limit)
    return ('…' if start else '')+clean[start:end]+('…' if end<len(clean) else '')

def find_content(adapter,scan,query,ocr=None,semantic_contents=None,evidence=None):
    from signature_assets import includes_signature_assets
    matches_found=[]; incomplete=[]; scanned_attachments=0
    ocr_calls=0;ocr_limit_hit=False
    def limited_ocr(image):
        nonlocal ocr_calls,ocr_limit_hit
        if ocr_calls>=OCR_PAGE_LIMIT:
            ocr_limit_hit=True;raise ValueError('Достигнут лимит OCR за один запрос')
        ocr_calls+=1
        return ocr(image)
    bounded_ocr=limited_ocr if ocr is not None else None
    for mail in scan.messages:
        message_hit=matches(query,mail.subject+' '+mail.text)
        attached=[]
        if evidence is not None and message_hit:
            fragment=matching_excerpt(query,mail.subject+' '+mail.text)
            if fragment: evidence.setdefault(mail.id,[]).append(('тема или текст письма',fragment))
        for attachment in mail.attachments:
            if attachment.signature_decoration and not includes_signature_assets(query):
                continue
            if matches(query,attachment.name): attached.append((attachment,'совпадение в названии'))
            if scanned_attachments>=SCAN_ATTACHMENT_LIMIT:
                if 'Достигнут предел проверки вложений.' not in incomplete: incomplete.append('Достигнут предел проверки вложений.')
                continue
            scanned_attachments+=1
            try:
                content,status=attachment_text(adapter,mail,attachment,bounded_ocr)
                if semantic_contents is not None and mail.id in semantic_contents:
                    semantic_contents[mail.id]=(semantic_contents[mail.id]+' '+attachment.name+' '+content)[:1200]
                if 'частично' in status.casefold() and 'Некоторые документы прочитаны частично.' not in incomplete:
                    incomplete.append('Некоторые документы прочитаны частично.')
                if matches(query,content) and not any(a.id==attachment.id for a,_ in attached):
                    attached.append((attachment,'совпадение в содержимом'))
                if evidence is not None and matches(query,content):
                    fragment=matching_excerpt(query,content)
                    if fragment:evidence.setdefault(mail.id,[]).append(('текст вложения «'+attachment.name+'»',fragment))
            except Exception:
                if 'Часть вложений не удалось прочитать; проверьте OCR и поддерживаемые форматы.' not in incomplete:
                    incomplete.append('Часть вложений не удалось прочитать; проверьте OCR и поддерживаемые форматы.')
        if message_hit or attached: matches_found.append((mail,message_hit,attached))
    if ocr_limit_hit: incomplete.append(f'Достигнут лимит OCR: {OCR_PAGE_LIMIT} изображений или страниц за запрос.')
    return matches_found,incomplete

def sender_candidates(messages,query):
    target=query.strip().casefold(); found={}
    for mail in messages:
        if mail.excluded: continue # draft is not a received message
        name,address=parseaddr(mail.sender);address=address.casefold()
        if not address or '@' not in address: continue
        if (target==address if '@' in target else target and (target in name.casefold() or target in address)):
            found[address]=name or address
    return found

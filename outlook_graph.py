"""Personal Outlook.com, delegated Microsoft Graph access, read-only and in-memory auth."""
from urllib.parse import quote, urlsplit
import requests
from mail_provider import Attachment, Mail, MAX_ATTACHMENT_BYTES
from chat_search import Scan

class OutlookGraphProvider:
    kind='outlook-com';readonly=True;allow_send=False
    def __init__(self,token):
        self._token=token;self._session=requests.Session();self._session.trust_env=False
        self._messages={};self._allowed=set();self.mailbox=''
    @classmethod
    def connect(cls,client_id,log):
        import msal
        if not client_id.strip(): raise ValueError('Укажите Application (client) ID Microsoft в поле «Доменный логин / Client ID».')
        auth=msal.PublicClientApplication(client_id.strip(),authority='https://login.microsoftonline.com/consumers')
        flow=auth.initiate_device_flow(scopes=['User.Read','Mail.Read'])
        if 'user_code' not in flow: raise RuntimeError('Не удалось начать авторизацию Microsoft: '+flow.get('error','unknown'))
        log('Вход Microsoft: откройте '+flow['verification_uri']+' и введите код '+flow['user_code']+'. Пароль вводится только на сайте Microsoft.')
        result=auth.acquire_token_by_device_flow(flow)
        if 'access_token' not in result: raise RuntimeError('Вход Microsoft не завершён: '+result.get('error','unknown'))
        provider=cls(result['access_token']);profile=provider._get('/v1.0/me?$select=mail,userPrincipalName')
        provider.mailbox=profile.get('mail') or profile.get('userPrincipalName') or 'outlook-com'
        return provider
    def _get(self,path):
        url=path if path.startswith('https://') else 'https://graph.microsoft.com'+path
        parsed=urlsplit(url)
        if parsed.scheme!='https' or parsed.hostname!='graph.microsoft.com' or parsed.username or parsed.password or parsed.port not in (None,443):
            raise ValueError('Недопустимый адрес Microsoft Graph.')
        response=self._session.get(url,headers={'Authorization':'Bearer '+self._token,'Prefer':'outlook.body-content-type="text"'},timeout=30,allow_redirects=False)
        if response.status_code!=200: raise RuntimeError(f'Microsoft Graph: HTTP {response.status_code}.')
        return response.json()
    def _pages(self,path):
        while path:
            result=self._get(path)
            for item in result.get('value',[]): yield item
            path=result.get('@odata.nextLink')
    def scan(self,limit=500,stop=None,progress=None):
        excluded={self._get('/v1.0/me/mailFolders/deleteditems?$select=id')['id'],self._get('/v1.0/me/mailFolders/junkemail?$select=id')['id']}
        folders={};queue=[('/v1.0/me/mailFolders?$top=100',False)]
        while queue:
            if stop and stop.is_set(): return Scan([],False,['Сканирование остановлено пользователем.'],'Outlook.com')
            path,parent_excluded=queue.pop(0)
            for folder in self._pages(path):
                fid=folder['id'];blocked=parent_excluded or fid in excluded
                if not blocked: folders[fid]=folder.get('displayName','папка')
                if folder.get('childFolderCount',0): queue.append(('/v1.0/me/mailFolders/'+quote(fid,safe='')+'/childFolders?$top=100',blocked))
        self._allowed=set(folders);result=Scan(scope='основной Outlook.com; доступные обычные папки кроме спама и корзины')
        self._messages={}
        for fid,name in folders.items():
            path='/v1.0/me/mailFolders/'+quote(fid,safe='')+'/messages?$top=50&$select=id,parentFolderId,subject,from,body,receivedDateTime,isDraft,hasAttachments'
            try:
                for item in self._pages(path):
                    if stop and stop.is_set(): result.complete=False;result.warnings.append('Сканирование остановлено пользователем.');return result
                    if len(result.messages)>=limit: result.complete=False;result.warnings.append(f'Достигнут предел {limit} писем.');return result
                    if item.get('parentFolderId')!=fid: result.complete=False;result.warnings.append('Письмо переместилось во время поиска.');continue
                    mid=item['id'];sender=item.get('from',{}).get('emailAddress',{})
                    address=sender.get('address','');display=sender.get('name','').replace('<','').replace('>','')
                    label=f'{display} <{address}>' if display and address else address
                    if not item.get('isDraft') and '@' not in address: result.complete=False;result.warnings.append('Некоторые отправители не определены.')
                    text=item.get('body',{}).get('content','') or ''
                    if len(text)>12000 and 'Текст некоторых писем ограничен 12000 символами.' not in result.content_warnings: result.content_warnings.append('Текст некоторых писем ограничен 12000 символами.')
                    attachments=[]
                    if item.get('hasAttachments'):
                        attachment_path='/v1.0/me/messages/'+quote(mid,safe='')+'/attachments?$select=id,name,size'
                        for attachment in self._pages(attachment_path):
                            if attachment.get('@odata.type')=='#microsoft.graph.fileAttachment': attachments.append(Attachment(attachment['id'],attachment.get('name') or 'attachment',attachment.get('size') or 0))
                            else: result.content_warnings.append('Некоторые типы вложений не поддерживаются.')
                    mail=Mail(mid,label,item.get('subject') or '',text[:12000],item.get('receivedDateTime') or '',attachments=attachments,excluded=bool(item.get('isDraft')),folder=name)
                    result.messages.append(mail);self._messages[mid]=mail
                    if progress: progress(len(result.messages))
            except Exception as error:
                result.complete=False;result.warnings.append(f'Папка «{name}» не полностью проверена ({type(error).__name__}).')
        return result
    def download(self,message_id,attachment_id):
        import base64
        message=self._get('/v1.0/me/messages/'+quote(message_id,safe='')+'?$select=parentFolderId')
        if message.get('parentFolderId') not in self._allowed: raise ValueError('Письмо вне области поиска.')
        item=self._get('/v1.0/me/messages/'+quote(message_id,safe='')+'/attachments/'+quote(attachment_id,safe=''))
        if item.get('@odata.type')!='#microsoft.graph.fileAttachment' or item.get('size',0)>MAX_ATTACHMENT_BYTES: raise ValueError('Вложение не поддерживается или больше 20 МБ.')
        data=base64.b64decode(item.get('contentBytes',''),validate=True)
        if len(data)>MAX_ATTACHMENT_BYTES: raise ValueError('Вложение больше 20 МБ.')
        return data
    def collect(self,limit,reprocess,all_mail,stop,progress):
        scan=self.scan(limit=2147483647 if all_mail else limit,stop=stop)
        return [m.id for m in scan.messages if m.folder.casefold() in ('inbox','входящие')]
    def get(self,message_id): return self._messages[message_id]
    def style_samples(self,recipient): return []
    def classify(self,*args): raise PermissionError('Outlook.com подключён только для чтения.')
    def send(self,*args): raise PermissionError('Отправка через Outlook.com пока не реализована.')

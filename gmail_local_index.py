"""Local, read-only Gmail snapshot updated via Gmail history cursors."""
import hashlib
import json
import os
import tempfile
from pathlib import Path

MAX_CACHE_BYTES=64*1024*1024

def _status(error):
    return getattr(getattr(error,'resp',None),'status',None)

def _visible(raw):
    return not (set(raw.get('labelIds',[])) & {'SPAM','TRASH'})

def _path(root,mailbox):
    key=hashlib.sha256(mailbox.casefold().encode('utf-8')).hexdigest()
    return Path(root)/('gmail-'+key+'.json')

def _read_cache(path, mailbox):
    try:
        if path.stat().st_size>MAX_CACHE_BYTES:return None
        data=json.loads(path.read_text(encoding='utf-8'))
        if (not isinstance(data,dict) or data.get('version')!=1 or
            data.get('mailbox','').casefold()!=mailbox.casefold() or
            not isinstance(data.get('cursor'),str) or not data['cursor'] or
            not isinstance(data.get('messages'),list) or not isinstance(data.get('complete'),bool)):
            return None
        messages=data['messages']
        if any(not isinstance(m,dict) or not isinstance(m.get('id'),str) for m in messages):return None
        if len({m['id'] for m in messages})!=len(messages):return None
        return data
    except (OSError,ValueError,TypeError,AttributeError):
        return None

def _write_cache(path,mailbox,cursor,messages,complete):
    data=json.dumps({'version':1,'mailbox':mailbox,'cursor':cursor,'messages':messages,'complete':complete},ensure_ascii=False,separators=(',',':')).encode('utf-8')
    if len(data)>MAX_CACHE_BYTES:return False
    path.parent.mkdir(parents=True,exist_ok=True)
    name=None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent,prefix='.gmail-index-',delete=False) as f:
            name=f.name;f.write(data);f.flush();os.fsync(f.fileno())
        os.replace(name,path);name=None
    finally:
        if name:
            try:os.unlink(name)
            except FileNotFoundError:pass
    return True

def _history(users, cursor, existing, read, stop):
    messages={m['id']:m for m in existing}
    changed=set();token=None;seen=set();final_cursor=None
    while True:
        params={'userId':'me','startHistoryId':cursor,'maxResults':500}
        if token:params['pageToken']=token
        page=read(users.history().list(**params),stop)
        for record in page.get('history',[]):
            for kind in ('messagesAdded','messagesDeleted','labelsAdded','labelsRemoved'):
                for entry in record.get(kind,[]):
                    message=entry.get('message',{})
                    if message.get('id'):changed.add(message['id'])
        final_cursor=page.get('historyId') or final_cursor
        token=page.get('nextPageToken')
        if not token:break
        if token in seen:raise RuntimeError('Gmail повторил страницу истории; индекс не изменён.')
        seen.add(token)
    if not isinstance(final_cursor,str) or not final_cursor:
        raise RuntimeError('Gmail не вернул маркер истории; индекс не изменён.')
    api=users.messages()
    for msg_id in changed:
        try:raw=read(api.get(userId='me',id=msg_id,format='full'),stop)
        except Exception as error:
            if _status(error)==404:
                messages.pop(msg_id,None);continue
            raise
        if _visible(raw):messages[msg_id]=raw
        else:messages.pop(msg_id,None)
    def received(raw):
        try:return int(raw.get('internalDate',0))
        except (ValueError,TypeError):return 0
    return final_cursor,sorted(messages.values(),key=received,reverse=True)

def _latest(users,messages,limit,read,stop):
    """Reconcile a bounded index with Gmail IDs; fetch bodies only if missing."""
    api=users.messages();cached={m['id']:m for m in messages};ids=[];seen=set();pages=set();token=None
    while True:
        args={'userId':'me','q':'-in:spam -in:trash','maxResults':min(100,limit+1)}
        if token:args['pageToken']=token
        page=read(api.list(**args),stop)
        for ref in page.get('messages',[]):
            mid=ref['id']
            if mid in seen:continue
            seen.add(mid);ids.append(mid)
            if len(ids)>limit:break
        if len(ids)>limit:break
        token=page.get('nextPageToken')
        if not token:break
        if token in pages:raise RuntimeError('Gmail повторил страницу списка писем; индекс не изменён.')
        pages.add(token)
    complete=len(ids)<=limit; result=[]; missing=False
    for mid in ids[:limit]:
        raw=cached.get(mid)
        if raw is None:
            try:raw=read(api.get(userId='me',id=mid,format='full'),stop)
            except Exception as error:
                if _status(error)==404:missing=True;continue
                raise
        if _visible(raw):result.append(raw)
        else:missing=True
    return result,complete and not missing

def scan(gmail,mailbox,root,limit,read,stop=None,progress=None):
    """Return raw messages, completeness and explicit notes; never change mail."""
    users=gmail.users()
    profile=read(users.getProfile(userId='me'),stop)
    actual=profile.get('emailAddress','')
    if not isinstance(actual,str) or actual.casefold()!=mailbox.casefold():
        raise ValueError('Подключённый Gmail не совпадает с выбранным ящиком. Переподключите почту.')
    path=_path(root,actual)
    cache=_read_cache(path,actual)
    if cache and len(cache['messages'])<=limit:
        try:
            cursor,messages=_history(users,cache['cursor'],cache['messages'],read,stop)
        except Exception as error:
            if _status(error)!=404:raise
            cache=None
        else:
            complete=cache['complete']
            if not complete or len(messages)>limit:
                messages,complete=_latest(users,messages,limit,read,stop)
            saved=_write_cache(path,actual,cursor,messages,complete)
            notes=[] if complete else [f'Достигнут предел {limit} писем или данные изменились во время сканирования.']
            if not saved:notes.append('Локальный индекс не сохранён: превышен размер 64 МБ.')
            return messages,complete,notes
    cursor=profile.get('historyId')
    if not isinstance(cursor,str) or not cursor:
        raise ValueError('Gmail не вернул маркер синхронизации.')
    api=users.messages();messages=[];seen=set();pages=set();token=None;truncated=False
    while True:
        args={'userId':'me','q':'-in:spam -in:trash','maxResults':min(100,limit+1)}
        if token:args['pageToken']=token
        page=read(api.list(**args),stop)
        for ref in page.get('messages',[]):
            msg_id=ref['id']
            if msg_id in seen:continue
            if len(messages)>=limit:
                truncated=True;break
            seen.add(msg_id)
            try:raw=read(api.get(userId='me',id=msg_id,format='full'),stop)
            except Exception as error:
                if _status(error)==404:continue
                raise
            if _visible(raw):messages.append(raw)
            if progress:progress(len(messages))
        if truncated:break
        token=page.get('nextPageToken')
        if not token:break
        if token in pages:raise RuntimeError('Gmail повторил страницу списка писем; индекс не изменён.')
        pages.add(token)
    cursor,messages=_history(users,cursor,messages,read,stop)
    complete=True
    if truncated or len(messages)>limit:
        messages,complete=_latest(users,messages,limit,read,stop)
    saved=_write_cache(path,actual,cursor,messages,complete)
    notes=[] if complete else [f'Достигнут предел {limit} писем или данные изменились во время сканирования.']
    if not saved:notes.append('Локальный индекс не сохранён: превышен размер 64 МБ.')
    return messages,complete,notes

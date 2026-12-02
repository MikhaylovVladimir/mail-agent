"""Select only a unique matching attachment, tied to the connected mailbox."""
import hashlib
from pathlib import Path
from chat_search import find_content
from mail_provider import storage_key,source_reference
from catalog import Catalog

def find_draft_attachment(adapter,query,folder,ocr=None,endpoint=None):
    scan=adapter.scan()
    from semantic_search import LIMIT as SEMANTIC_LIMIT
    semantic_contents={mail.id:'' for mail in scan.messages[:SEMANTIC_LIMIT]} if endpoint else None
    hits,notes=find_content(adapter,scan,query,ocr,semantic_contents)
    candidates=[(mail,attachment,why) for mail,_,attachments in hits for attachment,why in attachments]
    if not scan.complete or any('предел проверки вложений' in note.casefold() for note in notes):
        raise ValueError('Поиск файла неполный: нельзя надёжно выбрать единственное вложение. Уточните запрос или выберите файл вручную.')
    if not candidates:
        detail=' '.join([*scan.warnings,*notes])
        if endpoint:
            try:
                from semantic_search import similar_messages
                related,partial=similar_messages(endpoint,query,scan.messages,attachment_texts=semantic_contents)
                choices=[f'{a.name} — {mail.sender or "отправитель неизвестен"}, {mail.date or "дата неизвестна"}'
                         for mail,_ in related for a in mail.attachments][:8]
                if choices:
                    scope=' Смысловой поиск ограничен первыми 50 письмами.' if partial else ''
                    raise ValueError('Точного совпадения файла нет. Возможно, подойдут: '+
                                     '; '.join(choices)+'. Проверьте и выберите файл вручную.'+scope+' '+detail)
            except ValueError as error:
                if str(error).startswith('Точного совпадения файла нет.'): raise
            except Exception:
                pass
        raise ValueError(f'Файл по запросу «{query}» не найден. {detail} Уточните название или выберите файл вручную.')
    if len(candidates)>1:
        values='; '.join(f'{a.name} — {m.sender}, {m.date or "без даты"}' for m,a,_ in candidates[:8])
        raise ValueError(f'Найдено несколько файлов: {values}. Уточните название или выберите файл вручную.')
    mail,attachment,why=candidates[0]
    data=adapter.download(mail.id,attachment.id)
    root=Path(folder).expanduser().resolve()
    destination=root/storage_key(adapter,mail.id)
    if not destination.resolve().is_relative_to(root): raise ValueError('Небезопасный путь хранилища.')
    destination.mkdir(parents=True,exist_ok=True)
    safe=''.join(c if c.isalnum() or c in ' ._-' else '_' for c in attachment.name).strip(' .')[:120] or 'attachment'
    identity=hashlib.sha256(attachment.id.encode('utf-8')).hexdigest()[:16]
    path=destination/(identity+'_'+safe)
    if not path.resolve().is_relative_to(root): raise ValueError('Небезопасный путь вложения.')
    if path.exists() and path.read_bytes()!=data: raise ValueError('Сохранённый файл отличается от вложения. Выберите файл вручную.')
    path.write_bytes(data)
    Catalog(root).record_source(path,{'filename':attachment.name,'sender':mail.sender,'date':mail.date,
        'subject':mail.subject,'message_id':source_reference(adapter,mail.id),
        'provider':adapter.kind,'mailbox':adapter.mailbox,'remote_id':mail.id})
    caution=[]
    if not scan.complete: caution.append('Просмотрены не все письма.')
    caution.extend(scan.content_warnings);caution.extend(notes)
    return str(path),f'{attachment.name} · от {mail.sender} · {mail.date or "дата неизвестна"} · {why}',caution

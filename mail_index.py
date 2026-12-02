"""Read-only first-connection attachment indexing, with resumable file copies."""
import hashlib
import json
import os
import tempfile
from pathlib import Path
from catalog import Catalog
from mail_provider import MAX_ATTACHMENT_BYTES, source_reference, storage_key

def marker_path(private, adapter, folder):
    identity='\0'.join((adapter.kind,adapter.mailbox.casefold(),str(Path(folder).expanduser().resolve())))
    return Path(private)/('indexed-'+hashlib.sha256(identity.encode()).hexdigest()+'.json')

def initial_index(adapter, folder, private, stop, log):
    root=Path(folder).expanduser().resolve()
    marker=marker_path(private,adapter,root)
    if marker.exists():
        log('Первичное сканирование этого ящика уже выполнено.');return
    log('Первое подключение: собираю список писем во всех доступных папках, кроме спама и корзины.')
    def progress(n):
        if n % 25 == 0: log(f'Просмотрено писем: {n}.')
    scan=adapter.scan(limit=2_147_483_647,stop=stop,progress=progress)
    log(f'Просмотрено писем: {len(scan.messages)}. '+scan.scope)
    if stop.is_set():
        log('Сканирование остановлено. При следующем подключении можно продолжить.');return
    catalog=Catalog(root); saved=0; skipped=0; failed=0; decorative=0
    for mail in scan.messages:
        for attachment in mail.attachments:
            if stop.is_set():
                log('Сканирование остановлено. Уже сохранённые файлы останутся на месте.');return
            if attachment.signature_decoration:
                decorative+=1;continue
            if attachment.size>MAX_ATTACHMENT_BYTES:
                skipped+=1;continue
            try:
                destination=root/storage_key(adapter,mail.id)
                if not destination.resolve().is_relative_to(root): raise ValueError('Небезопасный путь')
                destination.mkdir(parents=True,exist_ok=True)
                safe=''.join(c if c.isalnum() or c in ' ._-' else '_' for c in attachment.name).strip(' .')[:120] or 'attachment'
                identity=hashlib.sha256(attachment.id.encode('utf-8')).hexdigest()[:16]
                path=destination/(identity+'_'+safe)
                if not path.resolve().is_relative_to(root): raise ValueError('Небезопасный путь')
                if not path.exists():
                    data=adapter.download(mail.id,attachment.id)
                    if len(data)>MAX_ATTACHMENT_BYTES: raise ValueError('Файл больше 20 МБ')
                    temporary=None
                    try:
                        with tempfile.NamedTemporaryFile(dir=destination,prefix='.download-',delete=False) as output:
                            temporary=Path(output.name);output.write(data)
                        os.replace(temporary,path)
                    finally:
                        if temporary and temporary.exists(): temporary.unlink()
                catalog.record_source(path,{'filename':attachment.name,'sender':mail.sender,'date':mail.date,
                    'subject':mail.subject,'message_id':source_reference(adapter,mail.id),
                    'provider':adapter.kind,'mailbox':adapter.mailbox,'remote_id':mail.id})
                saved+=1
                if saved % 10 == 0: log(f'Сохранено вложений: {saved}.')
            except Exception as error:
                failed+=1;log(f'Не удалось сохранить вложение «{attachment.name}» ({type(error).__name__}).')
    log('Обновляю локальный каталог вложений.')
    try: count=catalog.scan(stop=stop)
    except InterruptedError:
        log('Индексация остановлена; файлы сохранены, каталог можно обновить при следующем подключении.');return
    details=f'Каталог: {count} файлов; сохранено вложений: {saved}; оформительских изображений подписи пропущено: {decorative}; больше 20 МБ: {skipped}; ошибок: {failed}.'
    if scan.warnings: details+=' Ограничения: '+'; '.join(scan.warnings)
    if not scan.complete or failed:
        log(details+' Сканирование неполное; при следующем подключении повторим.');return
    marker.parent.mkdir(parents=True,exist_ok=True)
    temporary=marker.with_suffix('.tmp')
    temporary.write_text(json.dumps({'messages':len(scan.messages),'attachments':saved,'skipped':skipped},ensure_ascii=False),encoding='utf-8')
    temporary.replace(marker)
    log(details+' Первичное сканирование завершено.')

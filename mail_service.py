"""Provider-independent classification pipeline, shared by EWS and offline demo."""
import json
from pathlib import Path
from catalog import Catalog
from mail_provider import CATEGORIES,eligible,storage_key,source_reference,MAX_ATTACHMENT_BYTES
from mail_safety import suspicious_mail

def sort_mail(provider,settings,classify_model,system,stop,log,progress,reprocess=False,all_mail=False):
    limit=int(settings['limit'])
    if not 1<=limit<=500: raise ValueError('Выберите от 1 до 500 писем за запуск.')
    ids=provider.collect(limit,reprocess,all_mail,stop,log)
    if stop.is_set():
        log('Сбор остановлен. Письма не изменены.');return
    done=skipped=invalid=0
    log(f'Найдено входящих: {len(ids)}. Источник: {provider.kind}; ящик: {provider.mailbox}.')
    if provider.readonly: log('Режим чтения: категории показываются только в журнале; серверные письма не изменяются.')
    for index,message_id in enumerate(ids,1):
        if stop.is_set(): break
        mail=provider.get(message_id)
        if mail.excluded or not eligible(mail.categories,reprocess):
            skipped+=1;continue
        if suspicious_mail(mail.subject,mail.text):
            skipped+=1;log(f'{index}: в письме обнаружены инструкции для ассистента; требуется ручная проверка, категория не изменена.')
            progress(index,len(ids));continue
        prompt=json.dumps({'from':mail.sender,'subject':mail.subject,'text':mail.text[:12000]},ensure_ascii=False)
        answer=classify_model(settings['endpoint'],settings['model'],system,prompt).strip()
        if answer not in CATEGORIES:
            invalid+=1;log('Неверный ответ модели; письмо не изменено.');continue
        if answer!='Карантин':
            destination=Path(settings['folder']).expanduser().resolve()/storage_key(provider,message_id)
            for number,attachment in enumerate(mail.attachments):
                if attachment.signature_decoration: continue
                if attachment.size>MAX_ATTACHMENT_BYTES: raise ValueError('Вложение больше 20 МБ; письмо не помечено обработанным.')
                data=provider.download(message_id,attachment.id)
                if len(data)>MAX_ATTACHMENT_BYTES: raise ValueError('Вложение больше 20 МБ.')
                destination.mkdir(parents=True,exist_ok=True)
                safe=''.join(c if c.isalnum() or c in ' ._-' else '_' for c in attachment.name).strip(' .')[:150] or 'attachment'
                saved=destination/f'{number}_{safe}'
                saved.write_bytes(data)
                Catalog(settings['folder']).record_source(saved,{'filename':attachment.name,'sender':mail.sender,
                    'date':mail.date,'subject':mail.subject,'message_id':source_reference(provider,message_id),
                    'provider':provider.kind,'mailbox':provider.mailbox,'remote_id':message_id})
        else: log('Карантин: вложения не скачиваются. В Exchange меняется только категория, без перемещения и удаления.')
        if not provider.readonly: provider.classify(message_id,answer)
        done+=1;log(f'{index}: «{mail.subject[:120]}» → {answer}'+(' (предпросмотр)' if provider.readonly else ''))
        progress(index,len(ids))
    log(f'{"Остановлено" if stop.is_set() else "Готово"}: обработано {done}; пропущено {skipped}; ошибок формата {invalid}.')

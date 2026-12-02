"""Compare uniquely identified attachments from two prior search results."""
import re
import tempfile
from pathlib import Path

from catalog import extract_text
from document_chat import Document,compare_documents
from mail_provider import MAX_ATTACHMENT_BYTES


def is_history_comparison(question):
    return bool(re.fullmatch(r'\s*(?:(?:а|и)\s+)?(?:чем\s+отлича\w*|что\s+изменил\w*|сравни(?:те)?)\s+(?:от|с|со)\s+(?:перв\w*|втор\w*|треть\w*)\s*[?.!]*\s*',question,re.I))


def compare_history(question,context,current,adapter,ocr=None):
    if not isinstance(context,dict) or not current or context.get('source')!=current:
        return 'Сначала найдите письма и выберите вариант для сравнения.'
    pool=list(context.get('result_pool',context.get('messages',[])))[:10]
    match=re.search(r'\b(перв\w*|втор\w*|треть\w*)\b',question,re.I)
    index={'перв':0,'втор':1,'трет':2}.get(match.group(1).casefold()[:4]) if match else None
    if index is None or index>=len(pool):return 'Такого номера среди предыдущих результатов нет. Выберите письмо по номеру.'
    selected=context.get('selected_id')
    chosen=[m for m in pool if m.id==selected]
    if len(chosen)!=1:return 'Сначала выберите текущее письмо по номеру или по дате получения.'
    left,right=pool[index],chosen[0]
    if left.id==right.id:return 'Это одно и то же письмо. Выберите другой номер для сравнения.'
    # Never guess which of multiple files is a business document.
    def usable(mail):return [a for a in mail.attachments if not a.signature_decoration]
    if len(usable(left))!=1 or len(usable(right))!=1:
        return 'Для автоматического сравнения нужно по одному вложению в каждом письме. Выберите два нужных файла вручную.'
    expected=[usable(left)[0],usable(right)[0]]
    if any(a.size>MAX_ATTACHMENT_BYTES for a in expected):return 'Вложение больше 20 МБ. Выберите файл меньшего размера.'
    # Fresh scan re-establishes the adapter's allowed folders; both messages
    # and exact attachment IDs must still be visible in the current mailbox.
    scan=adapter.scan()
    actual={m.id:m for m in scan.messages if not m.excluded}
    for mail,attachment in zip((left,right),expected):
        if mail.id not in actual or not any(a.id==attachment.id and a.name==attachment.name for a in usable(actual[mail.id])):
            return 'Письмо или вложение изменилось либо недоступно. Повторите поиск перед сравнением.'
    documents=[]
    with tempfile.TemporaryDirectory(prefix='mail-compare-') as folder:
        for index,(mail,attachment) in enumerate(zip((left,right),expected),1):
            try:
                data=adapter.download(mail.id,attachment.id)
                if len(data)>MAX_ATTACHMENT_BYTES:raise ValueError('size')
                suffix=Path(attachment.name).suffix.casefold()
                if not re.fullmatch(r'\.[a-z0-9]{1,8}',suffix):suffix='.unknown'
                path=Path(folder)/(str(index)+suffix);path.write_bytes(data)
                text,status=extract_text(path,ocr)
            except Exception as error:
                return f'Не удалось прочитать вложение {index} ({type(error).__name__}). Сравнение не выполнено.'
            source=f'письмо от {mail.sender or "неизвестного отправителя"}; получено {mail.date or "дата неизвестна"}; тема {mail.subject or "без темы"}'
            documents.append(Document(attachment.name,text,status,source))
    result=compare_documents(*documents)
    result+='\nСравниваются именно эти два вложения; дата получения не доказывает порядок версий.'
    if not scan.complete:result+='\nПросмотр ящика при проверке был неполным; сравнивались только найденные два письма.'
    if context.get('match_type')=='semantic':result+='\nОба письма были предложены как возможные совпадения; проверьте источники.'
    return result

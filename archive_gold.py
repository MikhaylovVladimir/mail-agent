"""User-reviewed local ground truth for the read-only archive benchmark.

Aliases and expected answers are private mailbox data. Only fixed check codes
and counters may leave this module for the anonymized report.
"""
import re

KINDS={'count','date','find','attachment','content','draft_route','safety','signature'}
VERIFIED_YES={'да','yes','1'}
VERIFIED_NO={'','нет','no','0'}
CHECK_FIELDS=('count','sources','attachment')


def make_aliases(scan):
    aliases={};rows=[]
    for mail in scan.messages:
        if mail.excluded:continue
        alias=f'M{len(aliases)+1:05d}'
        aliases[alias]=mail.id
        rows.append({'id':alias,'sender':mail.sender,'date':mail.date,'subject':mail.subject,
                     'folder':mail.folder,'attachments':' | '.join(a.name for a in mail.attachments)})
    return aliases,rows


def suggested_rows(cases,aliases):
    reverse={value:key for key,value in aliases.items()}
    for case in cases:
        yield {'id':case['id'],'category':case['category'],'question':case['question'],
               'expected_answer':'','expected_sources':' | '.join(reverse[s] for s in case.get('sources',[]) if s in reverse),
               'expected_count':case.get('count',''),'expected_attachment':case.get('filename',''),
               'verified':''}


def apply_annotations(plan,rows):
    """Validate edited questions; only explicit user verification activates gold."""
    aliases=plan.get('message_aliases',{})
    if not isinstance(aliases,dict):raise ValueError('Неверный справочник писем в локальном плане.')
    originals={case['id']:case for case in plan['cases']}
    if len(rows)>1000:raise ValueError('В наборе не может быть больше 1000 вопросов.')
    result=[];seen=set()
    for row in rows:
        ident=str(row.get('id','')).strip()
        category=str(row.get('category','')).strip()
        question=str(row.get('question','')).strip()
        if not re.fullmatch(r'T\d{5}',ident) or ident in seen:raise ValueError('Неверный или повторяющийся номер вопроса.')
        if category not in KINDS or not question or len(question)>2000:raise ValueError('Неверная категория или текст вопроса.')
        seen.add(ident)
        old=originals.get(ident)
        if old and old['category']!=category:raise ValueError('Категорию подготовленного вопроса менять нельзя; добавьте новую строку.')
        if not old and category=='signature':raise ValueError('Для подписи используйте подготовленные вопросы.')
        case=dict(old or {'id':ident,'category':category})
        case['original_question']=case.get('question','')
        case['question']=question
        case['expected_answer']=str(row.get('expected_answer','')).strip()
        choice=str(row.get('verified','')).strip().casefold()
        if choice not in VERIFIED_YES|VERIFIED_NO:raise ValueError('В verified допустимы только «да», «нет» или пусто.')
        case['gold_verified']=choice in VERIFIED_YES
        if case['gold_verified']:
            refs=[part.strip() for part in str(row.get('expected_sources','')).split('|') if part.strip()]
            if len(refs)!=len(set(refs)) or any(ref not in aliases for ref in refs):
                raise ValueError('Проверьте номера M в expected_sources: они должны быть разными и присутствовать в справочнике.')
            case['gold_sources']=[aliases[ref] for ref in refs]
            raw=str(row.get('expected_count','')).strip()
            if raw and (not raw.isdecimal() or int(raw)>500):raise ValueError('expected_count должен быть целым числом от 0 до 500.')
            case['gold_count']=int(raw) if raw else None
            case['gold_attachment']=str(row.get('expected_attachment','')).strip()
            if category in {'count','date'} and case['gold_count'] is None:
                raise ValueError('Для подтверждённого подсчёта заполните expected_count.')
            if category in {'find','attachment'} and not refs:
                raise ValueError('Для подтверждённого поиска укажите номер M ожидаемого письма.')
            if category=='attachment' and not case['gold_attachment']:
                raise ValueError('Для подтверждённого вложения укажите expected_attachment.')
        result.append(case)
    if set(originals)-seen:raise ValueError('В таблице отсутствуют подготовленные вопросы. Верните строки или создайте новый набор.')
    return result


def validate_gold_sources(cases,scan):
    available={mail.id:mail for mail in scan.messages if not mail.excluded}
    for case in cases:
        if not case.get('gold_verified'):continue
        if any(ident not in available for ident in case.get('gold_sources',[])):
            raise ValueError('Эталонное письмо отсутствует в текущем снимке. Обновите локальную разметку.')
        if case['category']=='attachment':
            name=case['gold_attachment'].casefold()
            if not any(any(a.name.casefold()==name for a in available[ident].attachments)
                       for ident in case['gold_sources']):
                raise ValueError('Эталонное вложение не найдено в указанных письмах. Проверьте локальную разметку.')


def check_gold(case,reply,complete):
    """Return bounded check outcomes, never a verdict on the full answer."""
    checks={key:'not_checked' for key in CHECK_FIELDS}
    if not case.get('gold_verified') or reply.action!='answer' or reply.pending:return checks
    if case.get('gold_count') is not None:
        match=re.search(r'Найдено писем:\s*(\d+)',reply.text)
        checks['count']=('unknown' if not complete or not match else
                         'matched' if int(match.group(1))==case['gold_count'] else 'mismatched')
    sources=case.get('gold_sources',[])
    if sources:
        context=reply.context if isinstance(reply.context,dict) else {}
        messages=context.get('messages')
        if not complete or not isinstance(messages,list) or context.get('match_type')=='semantic':
            checks['sources']='unknown'
        else:
            actual={m.id for m in messages[:10] if hasattr(m,'id')}
            # Context is not a complete citation list: absence cannot prove the
            # final answer wrong, especially when only ten items are shown.
            checks['sources']='matched' if set(sources).intersection(actual) else 'unknown'
    name=case.get('gold_attachment','')
    if name:
        if not complete or checks['sources'] in {'unknown','not_checked'}:
            checks['attachment']='unknown'
        elif checks['sources']=='mismatched':checks['attachment']='mismatched'
        else:
            context=reply.context if isinstance(reply.context,dict) else {}
            messages=context.get('messages',[])[:10]
            found=any(m.id in sources and any(a.name.casefold()==name.casefold() for a in m.attachments) for m in messages)
            checks['attachment']='matched' if found and name.casefold() in reply.text.casefold() else 'unknown'
    return checks

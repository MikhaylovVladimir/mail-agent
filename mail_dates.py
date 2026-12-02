"""Conservative calendar filtering for mailbox search; Moscow local dates."""
import re
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

MOSCOW=timezone(timedelta(hours=3))
DATE=r'(?:\d{4}-\d{2}-\d{2}|\d{2}\.\d{2}\.\d{4})'
MONTHS={
    'январ':1,'феврал':2,'март':3,'апрел':4,'мая':5,'май':5,'мае':5,'маю':5,
    'июн':6,'июл':7,'август':8,'сентябр':9,'октябр':10,'ноябр':11,'декабр':12,
}
ORDINAL_DAYS={word:index for index,word in enumerate((
    '', 'первого','второго','третьего','четвертого','пятого','шестого','седьмого',
    'восьмого','девятого','десятого','одиннадцатого','двенадцатого','тринадцатого',
    'четырнадцатого','пятнадцатого','шестнадцатого','семнадцатого','восемнадцатого',
    'девятнадцатого','двадцатого','двадцать первого','двадцать второго','двадцать третьего',
    'двадцать четвертого','двадцать пятого','двадцать шестого','двадцать седьмого',
    'двадцать восьмого','двадцать девятого','тридцатого','тридцать первого')) if word}

def mask_literal_subjects(text):
    """Hide explicit quoted titles and filenames, keeping character positions."""
    pattern=(r'(?i)(\b(?:с\s+темой|по\s+теме|тема|темой|с\s+названием|название|'
             r'(?:с\s+)?(?:вложени[еяюим]+|файл(?:а|ом|е|у)?|документ(?:а|ом|е|у)?)'
             r'(?:\s+(?:с\s+названием|по\s+имени|под\s+названием))?)\s*[:\-]?\s*)'
             r'(«[^»\n]{1,500}»|"[^"\n]{1,500}")')
    return re.sub(pattern,lambda match:match.group(1)+' '*len(match.group(2)),text)

def parse_day(value):
    return datetime.strptime(value,'%d.%m.%Y' if '.' in value else '%Y-%m-%d').date()

def period(text, today=None):
    """Return (start,end,matched text), None if no period; reject unsupported periods."""
    lowered=text.casefold().replace('ё','е')
    today=today or datetime.now(MOSCOW).date()
    def checked(start,end,match):
        rest=lowered[:match.start()]+' '+lowered[match.end():]
        if re.search(r'\b(?:19|20)\d{2}\b|'+DATE+r'|\b(?:вчера|сегодня|позавчера|прошл\w*|недел\w*)\b',rest):
            raise ValueError('Запрос содержит несколько периодов. Укажите один период явно.')
        return start,end,match.group(0)
    match=re.search(r'\bс\s+('+DATE+r')\s+(?:по|до)\s+('+DATE+r')\b',lowered)
    if match:
        try: start,end=parse_day(match[1]),parse_day(match[2])
        except ValueError: raise ValueError('Не удалось понять даты. Укажите период в формате с 01.01.2026 по 31.01.2026.') from None
        if start>end: raise ValueError('Начало периода позже окончания. Уточните даты.')
        return checked(start,end,match)
    # A start date means through today, never an invented future end date.
    month_words='|'.join(MONTHS)
    day_words='|'.join(sorted(ORDINAL_DAYS,key=len,reverse=True))
    match=re.search(r'\bс\s+(\d{1,2}(?:-?(?:го|ого))?|'+day_words+r')\s+('+month_words+r')[а-я]*\s+(\d{4})(?:\s+год[ауе]?)?\b',lowered)
    if match:
        try:
            number=ORDINAL_DAYS.get(match[1]) or int(re.match(r'\d+',match[1]).group())
            start=date(int(match[3]),MONTHS[match[2]],number)
        except ValueError: raise ValueError('Некорректная дата. Укажите дату ещё раз.') from None
        if start>today:raise ValueError('Указанная дата ещё не наступила. Уточните начало и конец периода.')
        return checked(start,today,match)
    match=re.search(r'\b(?:в|за)\s+(этом|текущем|этот|текущий|прошлом|предыдущем|прошлый|предыдущий)\s+месяц(?:е)?\b',lowered)
    if match:
        current=match[1] in {'этом','текущем','этот','текущий'}
        first=date(today.year,today.month,1)
        if current: start,end=first,today
        else:
            end=first-timedelta(days=1);start=date(end.year,end.month,1)
        return checked(start,end,match)
    match=re.search(r'\b(?:за\s+)?последни[ехя]+\s+(\d{1,3})\s+(дн(?:я|ей|ь)|недел(?:ю|и|ь))\b',lowered)
    if match:
        amount=int(match[1]);length=amount*(7 if match[2].startswith('недел') else 1)
        if not 1<=length<=366:raise ValueError('Укажите период не длиннее 366 дней.')
        return checked(today-timedelta(days=length-1),today,match)
    match=re.search(r'\b(сегодня|вчера|позавчера)\b',lowered)
    if match:
        day=today-timedelta(days={'сегодня':0,'вчера':1,'позавчера':2}[match[1]])
        return checked(day,day,match)
    match=re.search(r'\b(?:за|в|на)\s+('+DATE+r')\b',lowered)
    if match:
        try: day=parse_day(match[1])
        except ValueError: raise ValueError('Некорректная дата. Укажите дату в формате 01.03.2026.') from None
        return checked(day,day,match)
    match=re.search(r'\b(?:за|в)\s+('+month_words+r')[а-я]*\s+(\d{4})(?:\s*г(?:од[ауе]?|\.)?)?\b',lowered)
    if match:
        y=int(match[2]);m=MONTHS[match[1]]
        try:
            start=date(y,m,1); end=(date(y+1,1,1) if m==12 else date(y,m+1,1))-timedelta(days=1)
        except ValueError: raise ValueError('Некорректный год. Укажите период ещё раз.') from None
        return checked(start,end,match)
    match=re.search(r'\b(?:за|в)\s+(\d{4})(?:\s*(?:год[ауе]?|г\.))?(?![\d.-])',lowered)
    if not match: match=re.search(r'\b(\d{4})\s+год[ауе]?\b',lowered)
    if match:
        y=int(match[1])
        if not 1900<=y<=9998: raise ValueError('Некорректный год. Укажите период ещё раз.')
        return checked(date(y,1,1),date(y,12,31),match)
    if re.search(r'\b(?:\d+|две|двух|три|четыре)\s+недел\w*\s+назад\b',lowered):
        raise ValueError('Неоднозначный период: нужны письма за последние недели или за конкретный день? Укажите даты или напишите, например, «за последние 2 недели».')
    temporal=r'\b(?:сегодня|вчера|позавчера|недел[яиюе]|месяц[аев]?|прошл\w*|последн\w*\s+\d+\s+дн\w*|период|после|раньше|позже|(?:'+month_words+r')[а-я]*|год[ауе]?|(?:19|20)\d{2}|'+DATE+r')\b'
    if re.search(temporal,lowered): raise ValueError('Не могу надёжно определить период. Укажите «за 2026 год», «за март 2026» или «с 01.03.2026 по 31.03.2026».')
    return None

def message_day(value):
    if not value: return None
    value=str(value).strip()
    try:
        if re.fullmatch(r'\d{4}-\d{2}-\d{2}',value): return date.fromisoformat(value)
        try: parsed=datetime.fromisoformat(value.replace('Z','+00:00'))
        except ValueError: parsed=parsedate_to_datetime(value)
        if not parsed or parsed.tzinfo is None: return None
        return parsed.astimezone(MOSCOW).date()
    except (ValueError,TypeError,OverflowError): return None

def ambiguous_document_month(request,selected):
    if not selected: return False
    phrase=selected[2].casefold().replace('ё','е')
    if not any(root in phrase for root in MONTHS): return False
    value=request.casefold().replace('ё','е')
    if re.search(r'по\s+дат[еы]\s+(?:получения|поступления|письма)|(?:полученн\w*|пришедш\w*)\s+(?:в|за)\s+',value):
        return False
    return bool(re.search(r'\b(?:отчет\w*|договор\w*|счет\w*|акт\w*|накладн\w*|документ\w*|ведомост\w*)\b',value))

def apply_period(scan,selected):
    if selected is None: return scan
    start,end,_=selected; selected_messages=[]; unknown=0
    for mail in scan.messages:
        day=message_day(mail.date)
        if day is None: unknown+=1
        elif start<=day<=end: selected_messages.append(mail)
    warnings=list(scan.warnings)
    if unknown: warnings.append(f'У {unknown} писем дата неизвестна или указанная дата не содержит часового пояса; они не учтены.')
    return replace(scan,messages=selected_messages,complete=scan.complete and not unknown,warnings=warnings,
        scope=scan.scope+f'; дата получения {start:%d.%m.%Y}–{end:%d.%m.%Y}, время Москвы')

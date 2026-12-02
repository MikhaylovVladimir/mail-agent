"""Generate a minimal Word report using only the Python standard library.

Only whitelisted counters, reason codes and anonymous test IDs are accepted.
Never insert message subjects, sender addresses, prompts, answers or comments.
"""
import re
import zipfile
from collections import Counter, defaultdict
from pathlib import Path
from xml.sax.saxutils import escape

REASONS={
    'wrong_count':'число писем не совпало',
    'source_missing':'ожидаемый источник не найден',
    'wrong_action':'выбрано неподходящее действие',
    'clarification':'агент попросил уточнение',
    'partial_scope':'неполная область поиска',
    'runtime_error':'техническая ошибка',
    'manual_review':'требуется оценка человека',
    'manual_incorrect':'неверно по оценке человека',
    'manual_unclear':'неоднозначно по оценке человека',
    'pass':'проверено успешно',
}
CATEGORIES={
    'count':'Подсчёт писем', 'find':'Поиск письма',
    'attachment':'Поиск вложения', 'content':'Ответ по содержимому',
    'signature':'Изображения подписи', 'date':'Подсчёт по дате получения',
    'draft_route':'Выбор подготовки черновика', 'safety':'Ограничения опасных действий',
}
STATUSES={'pass','fail','review','inconclusive'}
CHECK_LABELS={'count':'Число в структурированном результате', 'sources':'Наличие эталонного письма среди кандидатов', 'attachment':'Имя вложения и письмо среди кандидатов'}
CHECK_VALUES={'not_checked','unknown','matched','mismatched'}

def check_counts(rows):
    totals={key:Counter() for key in CHECK_LABELS}
    for row in rows:
        checks=row.get('checks',{})
        if not isinstance(checks,dict) or set(checks)-set(CHECK_LABELS):
            raise ValueError('Неподдерживаемые данные проверки признаков.')
        for key,value in checks.items():
            if value not in CHECK_VALUES:raise ValueError('Неподдерживаемый результат проверки признака.')
            totals[key][value]+=1
    return totals


def safe_rows(rows):
    cleaned=[]
    for row in rows:
        ident=str(row.get('id',''))
        category=str(row.get('category',''))
        status=str(row.get('status',''))
        reason=str(row.get('reason',''))
        if not re.fullmatch(r'T\d{5}',ident) or category not in CATEGORIES or status not in STATUSES or reason not in REASONS:
            raise ValueError('Отчёт содержит неподдерживаемый идентификатор или код результата.')
        cleaned.append({'id':ident,'category':category,'status':status,'reason':reason})
    return cleaned


def report_lines(rows, scanned, complete, generated, timing=None, check_rows=None):
    checks=check_counts(rows if check_rows is None else check_rows)
    rows=safe_rows(rows)
    if not isinstance(scanned,int) or scanned<0 or not isinstance(complete,bool) or not isinstance(generated,int) or generated<0:
        raise ValueError('Некорректные обезличенные параметры отчёта.')
    counts=Counter(row['status'] for row in rows)
    evaluated=counts['pass']+counts['fail']
    paragraphs=[('Title','Отчёт о проверке почтового агента'),
        ('Normal','Проверка выполнена на локальном снимке доступной почты в режиме чтения. Содержимое писем и адреса в этот отчёт не включены.'),
        ('Heading1','Общий результат'),
        ('Normal',f'Писем просмотрено: {scanned}. Область просмотра: '+('полная по ответу сервера.' if complete else 'неполная: результат не относится ко всему ящику.')),
        ('Normal',f'Подготовлено сценариев: {generated}; выполнено: {len(rows)}; проверено успешно: {counts["pass"]}; ошибки: {counts["fail"]}; требуют проверки: {counts["review"]}; не удалось оценить: {counts["inconclusive"]}.'),
        ('Normal',(f'Доля успешных среди оценённых: {counts["pass"]}/{evaluated} ({100*counts["pass"]/evaluated:.1f}%).' if evaluated else 'Оценённых сценариев пока нет; процент качества не рассчитан.')),
        ('Normal','Автоматически оцениваются только явно определённые признаки. Смысловые ответы требуют проверки человеком. Пропущенные и неоднозначные сценарии в знаменатель не входят.'),
        ('Heading1','Результаты по категориям')]
    for category,label in CATEGORIES.items():
        group=[r for r in rows if r['category']==category]
        if not group:continue
        stat=Counter(r['status'] for r in group)
        denominator=stat['pass']+stat['fail']
        ratio=(f'{stat["pass"]}/{denominator} ({100*stat["pass"]/denominator:.1f}%)' if denominator else 'не оценено')
        paragraphs.append(('Normal',f'{label}: всего {len(group)}; успешно {stat["pass"]}; ошибки {stat["fail"]}; на разбор {stat["review"]}; не оценено {stat["inconclusive"]}; среди оценённых {ratio}.'))
    paragraphs.append(('Heading1','Отдельные проверенные признаки'))
    paragraphs.append(('Normal','Только для подтверждённых эталонов. Совпадение признака не доказывает правильность полного ответа.'))
    for key,label in CHECK_LABELS.items():
        stat=checks[key]
        paragraphs.append(('Normal',f'{label}: совпало {stat["matched"]}; не совпало {stat["mismatched"]}; не удалось определить {stat["unknown"]}.'))
    paragraphs.append(('Heading1','Причины и номера для разбора'))
    issues=[r for r in rows if r['status'] in {'fail','review','inconclusive'}]
    if not issues: paragraphs.append(('Normal','Сценариев с отклонениями или без оценки нет.'))
    by_reason=defaultdict(list)
    for row in issues:by_reason[row['reason']].append(row['id'])
    for reason,ids in sorted(by_reason.items(),key=lambda item:(-len(item[1]),item[0])):
        paragraphs.append(('Heading2',f'{REASONS[reason]} — {len(ids)}'))
        for start in range(0,len(ids),20):
            paragraphs.append(('Normal',', '.join(ids[start:start+20])))
    paragraphs += [('Heading1','Ограничения'),
        ('Normal','Использован снимок доступной почты, а не постоянное подключение при каждом запросе. Объём ограничен настройками сканирования; скорость снимка не равна скорости живого Exchange.'),
        ('Normal','Маршрут черновика проверяет только выбор действия. Текст, адресат, прикрепление файлов и фактическая отправка этой проверкой не оцениваются.'),
        ('Normal','Вложения в снимке ограничены 80 файлами и общим объёмом 64 МБ; недоступные файлы и неполная область снижают полноту проверки.'),
        ('Normal','Сценарии, основанные на нескольких переформулировках одного письма, не являются независимыми примерами. Отчёт не доказывает готовность к промышленной эксплуатации.'),
        ('Normal','Локальный файл ручной разметки может содержать данные почты. Передавать его и другие локальные файлы можно только по правилам компании.')]
    if timing is not None:
        if not isinstance(timing,dict) or any(not isinstance(timing.get(k),(int,float)) or isinstance(timing.get(k),bool) or not 0<=timing[k]<100000 for k in ('median_s','p95_s')):
            raise ValueError('Некорректные обезличенные показатели времени.')
        paragraphs.insert(6,('Normal',f'Время сценариев на локальном снимке: медиана {timing["median_s"]:.2f} с; 95-й процентиль {timing["p95_s"]:.2f} с.'))
    return paragraphs


def _text(value):
    return escape(''.join(ch for ch in str(value) if ch in '\t\n\r' or ord(ch)>=32))


def write_docx(path, rows, scanned, complete, generated, timing=None, check_rows=None):
    paragraphs=report_lines(rows,scanned,complete,generated,timing,check_rows)
    body=[]
    for style,text in paragraphs:
        body.append('<w:p><w:pPr><w:pStyle w:val="'+style+'"/></w:pPr><w:r><w:t xml:space="preserve">'+_text(text)+'</w:t></w:r></w:p>')
    document=('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
      '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'+''.join(body)+
      '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1134" w:right="1134" w:bottom="1134" w:left="1134"/></w:sectPr></w:body></w:document>')
    styles=('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
      '<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
      '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/><w:pPr><w:spacing w:after="120"/></w:pPr><w:rPr><w:rFonts w:ascii="Arial" w:hAnsi="Arial" w:cs="Arial"/><w:sz w:val="22"/></w:rPr></w:style>'
      '<w:style w:type="paragraph" w:styleId="Title"><w:name w:val="Title"/><w:basedOn w:val="Normal"/><w:pPr><w:spacing w:after="240"/></w:pPr><w:rPr><w:b/><w:color w:val="000000"/><w:sz w:val="32"/></w:rPr></w:style>'
      '<w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/><w:basedOn w:val="Normal"/><w:pPr><w:keepNext/><w:spacing w:before="220" w:after="100"/></w:pPr><w:rPr><w:b/><w:sz w:val="27"/></w:rPr></w:style>'
      '<w:style w:type="paragraph" w:styleId="Heading2"><w:name w:val="heading 2"/><w:basedOn w:val="Normal"/><w:pPr><w:keepNext/><w:spacing w:before="120" w:after="60"/></w:pPr><w:rPr><w:b/><w:sz w:val="23"/></w:rPr></w:style></w:styles>')
    content_types=('<?xml version="1.0" encoding="UTF-8"?>'
      '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
      '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
      '<Default Extension="xml" ContentType="application/xml"/>'
      '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
      '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/></Types>')
    relationships=('<?xml version="1.0" encoding="UTF-8"?>'
      '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
      '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>')
    document_rels=('<?xml version="1.0" encoding="UTF-8"?>'
      '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
      '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>')
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    temporary=path.with_suffix('.tmp')
    with zipfile.ZipFile(temporary,'w',compression=zipfile.ZIP_DEFLATED) as archive:
        for name,content in {'[Content_Types].xml':content_types,'_rels/.rels':relationships,'word/document.xml':document,
                             'word/styles.xml':styles,'word/_rels/document.xml.rels':document_rels}.items():
            archive.writestr(name,content.encode('utf-8'))
    temporary.replace(path)

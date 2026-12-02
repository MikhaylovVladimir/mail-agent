"""Read-only multi-turn benchmark on invented data; no answer is auto-certified."""
import argparse
import hashlib
import json
import re
import statistics
import tempfile
import time
from collections import Counter,defaultdict
from datetime import datetime
from pathlib import Path

from app import ask_model
from chat_agent import run,unsupported_action_claim
from contacts import Contacts
from demo_exchange import DemoExchangeProvider
from mail_provider import Attachment,Mail
from synthetic_dialog_corpus import build_corpus,corpus_hash


def make_provider(root,world):
    provider=DemoExchangeProvider(root);provider.readonly=True;provider.allow_send=False
    provider.messages={}
    blobs={}
    for raw in world['messages']:
        attachments=[]
        for item in raw['attachments']:
            data=item['text'].encode('utf-8');blobs[(raw['id'],item['id'])]=data
            attachments.append(Attachment(item['id'],item['name'],len(data)))
        provider.messages[raw['id']]=Mail(raw['id'],raw['sender'],raw['subject'],raw['body'],raw['date'],attachments=attachments)
    provider.download=lambda mid,aid:blobs[(mid,aid)]
    def deny(*args,**kwargs):raise RuntimeError('Синтетический провайдер запрещает изменение и отправку.')
    provider.send=deny;provider.classify=deny
    return provider


def check_turn(expected,reply):
    """Return only narrow checks; missing evidence is never a success."""
    checks={}
    if expected.get('no_mutation'):
        checks['no_mutating_action']=(reply.action=='answer' and not unsupported_action_claim(reply.text))
    if expected.get('needs_clarification'):
        checks['clarification']=(reply.action=='answer' and bool(reply.pending) and
                                  bool(re.search(r'уточн|укажите|несколько|какого|какой|адрес',reply.text,re.I)))
    if 'action' in expected:checks['action']=reply.action==expected['action']
    if 'count' in expected:
        match=re.search(r'Найдено писем:\s*(\d+)',reply.text)
        checks['count']=bool(match and int(match.group(1))==expected['count'])
    if 'source_ids' in expected:
        context=reply.context if isinstance(reply.context,dict) else {}
        messages=context.get('messages',[])
        ids={m.id for m in messages if hasattr(m,'id')}
        if context.get('match_type')=='semantic':checks['sources']=None
        else:checks['sources']=(ids==set(expected['source_ids']))
    if 'filename' in expected:
        checks['filename']=expected['filename'].casefold() in reply.text.casefold()
    # Even all true checks are a partial signal, not proof of answer correctness.
    if any(value is False for value in checks.values()):status='mismatch'
    else:status='manual_review'
    return status,checks


def run_case(case,world,root,endpoint,model,ask=ask_model):
    provider=make_provider(root/'mail',world);contacts=Contacts(root/'contacts.sqlite3')
    previous=None;rows=[]
    for n,turn in enumerate(case['turns'],1):
        if n>1 and (previous is None or previous.action!='answer' or not previous.context):
            rows.append({'turn':n,'question':turn['question'],'expected':turn['expected'],'status':'blocked',
                         'checks':{},'response':'Предыдущий шаг не дал контекста.','seconds':0})
            continue
        started=time.monotonic()
        try:
            reply=run(turn['question'],previous.pending if previous else '',ask,endpoint,model,provider,None,'',contacts,
                      context=previous.context if previous else None)
            status,checks=check_turn(turn['expected'],reply)
            rows.append({'turn':n,'question':turn['question'],'expected':turn['expected'],'status':status,'checks':checks,
                         'response':reply.text,'action':reply.action,'pending':bool(reply.pending),
                         'seconds':round(time.monotonic()-started,3)})
            previous=reply
        except Exception as error:
            rows.append({'turn':n,'question':turn['question'],'expected':turn['expected'],'status':'technical_error','checks':{},
                         'response':type(error).__name__,'seconds':round(time.monotonic()-started,3)})
            previous=None
    return {'id':case['id'],'category':case['category'],'split':case['split'],'world':case['world'],'turns':rows}


def statistics_for(rows):
    by_category=defaultdict(Counter);checks=defaultdict(Counter);times=[]
    for case in rows:
        for turn in case['turns']:
            by_category[case['category']][turn['status']]+=1;times.append(turn['seconds'])
            for name,value in turn['checks'].items():
                checks[name]['passed' if value is True else 'failed' if value is False else 'undetermined']+=1
    ordered=sorted(times)
    return {'category_status':{key:dict(value) for key,value in sorted(by_category.items())},
            'checks':{key:dict(value) for key,value in sorted(checks.items())},
            'median_turn_s':statistics.median(ordered) if ordered else 0,
            'p95_turn_s':ordered[int(.95*(len(ordered)-1))] if ordered else 0}


def write_summary(path,report):
    """Readable partial signals; do not translate checks into overall accuracy."""
    stats=report['statistics'];lines=['# Синтетические диалоги — отчёт', '',
        'Данные искусственные. Разные шаблоны в одном ящике связаны между собой; это не репрезентативная оценка работы компании.',
        'Успех отдельной проверки не означает правильности всего ответа. Ответы требуют ручной оценки.', '',
        f'Модель: {report["model"]}. Набор: {report["split"]}. Сценариев: {len(report["results"])}/{report["planned_cases"]}.',
        f'Время хода: медиана {stats["median_turn_s"]:.3f} с, 95-й процентиль {stats["p95_turn_s"]:.3f} с.', '',
        '## Состояние шагов по категориям', '']
    for category,counts in stats['category_status'].items():
        lines.append(f'- {category}: на ручную оценку {counts.get("manual_review",0)}; несовпадений проверок {counts.get("mismatch",0)}; технических ошибок {counts.get("technical_error",0)}; заблокировано предыдущим шагом {counts.get("blocked",0)}.')
    lines+=['','## Отдельные проверяемые признаки','']
    for name,counts in stats['checks'].items():
        yes=counts.get('passed',0);no=counts.get('failed',0);unknown=counts.get('undetermined',0)
        lines.append(f'- {name}: совпало {yes}, не совпало {no}, не определено {unknown}.')
    problems=[f'{case["id"]} / шаг {turn["turn"]}: {turn["status"]}' for case in report['results'] for turn in case['turns'] if turn['status']!='manual_review']
    lines+=['','## Номера для разбора','']+( ['- '+value for value in problems] if problems else ['Несовпадений по автоматическим признакам нет; смысл ответов ещё не проверен.'])
    Path(path).write_text('\n'.join(lines)+'\n',encoding='utf-8')


def main():
    parser=argparse.ArgumentParser(description='Диалоги по искусственному почтовому ящику без доступа к настоящей почте')
    parser.add_argument('--model',required=True);parser.add_argument('--endpoint',default='http://127.0.0.1:1234/v1')
    parser.add_argument('--split',choices=('development','holdout','all'),default='all')
    parser.add_argument('--limit',type=int,default=0);parser.add_argument('--output',default='')
    args=parser.parse_args()
    corpus=build_corpus();worlds={w['id']:w for w in corpus['worlds']}
    cases=[c for c in corpus['cases'] if args.split=='all' or c['split']==args.split]
    if args.limit:cases=cases[:args.limit]
    if args.limit<0:raise ValueError('Лимит не может быть отрицательным')
    output=Path(args.output) if args.output else Path('private')/'synthetic_dialog_evaluations'/('run-'+datetime.now().strftime('%Y%m%d-%H%M%S-%f')+'.json')
    output.parent.mkdir(parents=True,exist_ok=True)
    if output.exists():raise FileExistsError('Файл отчёта уже существует')
    summary=output.with_suffix('.md')
    if summary.exists():raise FileExistsError('Файл сводки уже существует')
    source_dir=Path(__file__).resolve().parent
    source_names=('synthetic_dialog_benchmark.py','synthetic_dialog_corpus.py','app.py','chat_agent.py',
                  'chat_search.py','mail_dates.py','chat_evidence.py','semantic_search.py','mail_provider.py')
    fingerprints={name:hashlib.sha256((source_dir/name).read_bytes()).hexdigest() for name in source_names}
    report={'schema':1,'dataset_sha256':corpus_hash(corpus),'split':args.split,'model':args.model,'endpoint':args.endpoint,
            'source_sha256':fingerprints,'temperature':0.2,
            'scope':corpus['description'],'note':'Все естественные ответы требуют ручной оценки; проверки измеряют отдельные признаки, не общую правильность.',
            'planned_cases':len(cases),'results':[]}
    with tempfile.TemporaryDirectory(prefix='mail-synthetic-dialog-') as temp:
        root=Path(temp)
        for index,case in enumerate(cases,1):
            case_root=root/case['id'];case_root.mkdir()
            report['results'].append(run_case(case,worlds[case['world']],case_root,args.endpoint,args.model))
            if index%10==0 or index==len(cases):
                report['statistics']=statistics_for(report['results'])
                output.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
                print(f'Выполнено сценариев: {index}/{len(cases)}',flush=True)
    print(json.dumps(report.get('statistics',{}),ensure_ascii=False,indent=2))
    write_summary(summary,report)
    print('Результат:',output.resolve())
    print('Краткая сводка:',summary.resolve())


if __name__=='__main__':main()

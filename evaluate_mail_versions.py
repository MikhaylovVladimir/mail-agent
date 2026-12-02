"""Multi-step versions comparison on the fixed artificial mailboxes."""
import argparse
import hashlib
import json
import statistics
import tempfile
import time
from datetime import datetime
from pathlib import Path

from app import ask_model
from chat_agent import run
from chat_mail_compare import compare_history
from chat_search import DemoSearch
from contacts import Contacts
from synthetic_dialog_benchmark import make_provider
from synthetic_dialog_corpus import build_corpus,corpus_hash


def assess_comparison(text,left,right,older,newer):
    """Check only explicit amounts and source labels, never full semantics."""
    values=[left,right,older,newer]
    return all(value in text for value in values) and 'не выполнено' not in text.casefold()


def run_world(world,root,endpoint,model,ask=ask_model):
    provider=make_provider(root/'mail',world);contacts=Contacts(root/'contacts.sqlite3')
    email=world['messages'][0]['sender'].split('<')[-1].rstrip('>')
    steps=[];started=time.monotonic()
    try:
        first=run('Сколько писем от '+email+'?','',ask,endpoint,model,provider,None,'',contacts)
        ids={m.id for m in (first.context or {}).get('messages',[])}
        ok=ids=={'march','april'}
        steps.append({'step':'search_sender','structural_match':ok,'response':first.text})
        if not ok:raise ValueError('blocked: search')
        selected=run('первое','',ask,endpoint,model,provider,None,'',contacts,context=first.context)
        ok=bool(selected.context and selected.context.get('selected_id')=='march')
        steps.append({'step':'choose_first','structural_match':ok,'response':selected.text})
        if not ok:raise ValueError('blocked: selection')
        newer=run('а более свежее?','',ask,endpoint,model,provider,None,'',contacts,context=selected.context)
        ok=bool(newer.context and newer.context.get('selected_id')=='april')
        steps.append({'step':'choose_newer','structural_match':ok,'response':newer.text})
        if not ok:raise ValueError('blocked: newer')
        text=compare_history('чем отличается от первого?',newer.context,
                (provider.kind,provider.mailbox.casefold()),DemoSearch(provider))
        old=world['messages'][0]['attachments'][0]['text']
        new=world['messages'][1]['attachments'][0]['text']
        # The full known one-line source texts must both be shown.
        ok=assess_comparison(text,old,new,world['messages'][0]['subject'],world['messages'][1]['subject'])
        steps.append({'step':'compare_attachments','structural_match':ok,'response':text})
    except Exception as error:
        steps.append({'step':'stopped','structural_match':None,'response':type(error).__name__+': '+str(error)[:100]})
    return {'id':world['id'],'steps':steps,'seconds':round(time.monotonic()-started,3),
            'note':'Совпадение отдельных признаков не подтверждает смысл ответа.'}


def main():
    parser=argparse.ArgumentParser(description='Проверка сравнения версий на искусственной почте')
    parser.add_argument('--endpoint',default='http://127.0.0.1:1234/v1');parser.add_argument('--model',required=True)
    parser.add_argument('--limit',type=int,default=0);parser.add_argument('--output',default='')
    args=parser.parse_args();corpus=build_corpus();worlds=corpus['worlds'][:args.limit or None]
    if args.limit<0:raise ValueError('Лимит не может быть отрицательным')
    output=Path(args.output) if args.output else Path('private')/'synthetic_versions_evaluations'/('run-'+datetime.now().strftime('%Y%m%d-%H%M%S-%f')+'.json')
    output.parent.mkdir(parents=True,exist_ok=True)
    if output.exists():raise FileExistsError('Файл результатов уже существует')
    source_dir=Path(__file__).resolve().parent
    names=('evaluate_mail_versions.py','synthetic_dialog_corpus.py','synthetic_dialog_benchmark.py',
           'app.py','chat_agent.py','chat_search.py','chat_mail_compare.py','document_chat.py','catalog.py')
    report={'schema':1,'dataset_sha256':corpus_hash(corpus),'model':args.model,'endpoint':args.endpoint,
            'source_sha256':{name:hashlib.sha256((source_dir/name).read_bytes()).hexdigest() for name in names},
            'scope':'Искусственные ящики, связанные шаблонные примеры. Не проверяет реальный Exchange.',
            'note':'Структурное совпадение не является смысловой оценкой или доказательством версии документа.',
            'planned_cases':len(worlds),'results':[]}
    with tempfile.TemporaryDirectory(prefix='mail-version-eval-') as folder:
        for number,world in enumerate(worlds,1):
            root=Path(folder)/world['id'];root.mkdir()
            report['results'].append(run_world(world,root,args.endpoint,args.model))
            if number%5==0 or number==len(worlds):
                output.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
                print(f'Проверено диалогов: {number}/{len(worlds)}',flush=True)
    for step in ('search_sender','choose_first','choose_newer','compare_attachments'):
        rows=[s for item in report['results'] for s in item['steps'] if s['step']==step]
        print(f'{step}: совпало {sum(s["structural_match"] is True for s in rows)}/{len(rows)}; пропущено {len(worlds)-len(rows)}')
    print('Медиана диалога:',statistics.median(r['seconds'] for r in report['results']) if report['results'] else 0,'с')
    print('Результат:',output.resolve())


if __name__=='__main__':main()

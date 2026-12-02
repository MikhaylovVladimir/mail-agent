"""Small reproducible smoke test with invented data, no mailbox connection."""
import argparse
import json
import statistics
import time
from app import ask_model
from chat_agent import run

CASES=[
 ('S01','В нашем выдуманном примере отчёт нужно сдать 12 мая.','Хорошо, отчёт сдают 12 мая.','А какого числа?',['12','мая']),
 ('S02','В выдуманном плане сначала подготовка, затем тестирование, затем внедрение.','Порядок: подготовка, тестирование, внедрение.','А что после тестирования?',['внедрен']),
 ('S03','В примере встреча состоится в синей комнате.','Понял, в синей комнате.','А в какой комнате?',['сине']),
 ('S04','В нашем примере проект называется Сосна.','Название проекта — Сосна.','А как он называется?',['сосн']),
 ('S05','В выдуманном примере за задачу отвечает Ольга.','За задачу отвечает Ольга.','А кто за нее отвечает?',['ольг']),
 ('S06','В нашем примере сначала проверим документ, а потом отправим его после подтверждения.','Сначала проверка, затем отправка после подтверждения.','А что делаем сначала?',['провер']),
]
def main():
    parser=argparse.ArgumentParser();parser.add_argument('--endpoint',default='http://127.0.0.1:22227/v1');parser.add_argument('--model',default='qwen3.5-9b');args=parser.parse_args()
    rows=[]
    for ident,first,previous,question,needles in CASES:
        history=[{'role':'user','text':first},{'role':'assistant','text':previous}]
        start=time.monotonic()
        try:
            reply=run(question,'',ask_model,args.endpoint,args.model,None,None,'',None,history=history)
            answer=reply.text;matched=reply.chat_turn and all(x in answer.casefold() for x in needles)
            state='совпали признаки' if matched else 'разобрать вручную'
        except Exception as error:
            answer=type(error).__name__;state='техническая ошибка'
        duration=round(time.monotonic()-start,2)
        rows.append({'id':ident,'status':state,'duration_s':duration,'answer':answer})
        print(json.dumps(rows[-1],ensure_ascii=False),flush=True)
    print(json.dumps({'cases':len(rows),'matched':sum(r['status']=='совпали признаки' for r in rows),
        'median_s':statistics.median(r['duration_s'] for r in rows),
        'note':'Искусственный короткий тест; совпадение слов не доказывает правильность полного ответа.'},ensure_ascii=False))
if __name__=='__main__':main()

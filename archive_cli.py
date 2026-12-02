"""Interactive local archive benchmark, separate from the normal GUI."""
import getpass
import sys
from datetime import datetime
from pathlib import Path

from app import PRIVATE, ask_model
from archive_evaluation import prepare, run_plan, update_report, MAX_CASES
from chat_search import ExchangeSearch
from connection_settings import load
from exchange_provider import ExchangeProvider, ExchangeSettings


def prompt(label,default=''):
    answer=input(label+(f' [{default}]' if default else '')+': ').strip()
    return answer or default


def connect():
    saved=load(PRIVATE/'mail-connection.json')
    print('\nПодключаемся только для чтения. Письма на сервере не изменяются, отправка запрещена.')
    endpoint=prompt('EWS HTTPS URL',saved.get('ews_url',''))
    mailbox=prompt('Адрес архивного ящика',saved.get('mailbox',''))
    username=prompt('Доменный логин',saved.get('username',''))
    ca=prompt('Путь к CA bundle (если нужен)',saved.get('ca_bundle',''))
    password=getpass.getpass('Пароль (не отображается и не записывается): ')
    settings=ExchangeSettings(endpoint,mailbox,username,readonly=True,allow_send=False,ca_bundle=ca)
    try:return ExchangeProvider.connect(settings,password)
    except Exception as error:
        raise RuntimeError('Не удалось подключиться к Exchange ('+type(error).__name__+'). Проверьте настройки и доступ.') from None


def choose_folder(root):
    candidates=sorted((p for p in root.iterdir() if p.is_dir() and (p/'LOCAL_PRIVATE_plan.json').exists()),
                      key=lambda p:p.name,reverse=True) if root.exists() else []
    if not candidates:raise ValueError('Нет подготовленного набора. Сначала выберите пункт 1.')
    for i,path in enumerate(candidates[:20],1):print(f'{i}. {path.name}')
    value=prompt('Номер набора','1')
    try:index=int(value)
    except ValueError:raise ValueError('Нужно ввести номер набора.') from None
    if not 1<=index<=min(len(candidates),20):raise ValueError('Неверный номер набора.')
    return candidates[index-1]


def new_folder(root):
    root.mkdir(parents=True,exist_ok=True)
    prefix=datetime.now().strftime('%Y-%m-%d_%H-%M-%S')
    folder=root/prefix;counter=1
    while folder.exists():folder=root/(prefix+'_'+str(counter));counter+=1
    return folder


def main():
    print('ПРОВЕРКА АРХИВНОЙ ПОЧТЫ — запуск движка агента в режиме чтения')
    print('1 — подготовить вопросы для ручной разметки')
    print('2 — запустить подготовленные сценарии и создать Word-отчёт')
    print('3 — обновить Word-отчёт после ручной оценки')
    print('4 — найти старые картинки подписей в локальном каталоге')
    print('Файлы LOCAL_PRIVATE содержат корпоративные данные и должны оставаться на компьютере компании.')
    root=PRIVATE/'archive_evaluations'
    choice=prompt('Выберите пункт','1')
    if choice=='1':
        value=prompt('Максимум сценариев (1–1000)','200')
        try:count=int(value)
        except ValueError:raise ValueError('Число сценариев должно быть целым.') from None
        if not 1<=count<=MAX_CASES:raise ValueError('Выберите от 1 до 1000 сценариев.')
        provider=connect();folder=new_folder(root)
        result=prepare(provider,ExchangeSearch(provider),folder,max_cases=count)
        print(f'Просмотрено писем: {result["scanned"]}; сформировано вопросов: {result["cases"]}.')
        if not result['complete']:print('Внимание: из-за ограничений просмотрены не все письма ящика.')
        print('Папка набора:',folder)
        print('Откройте LOCAL_PRIVATE_источники.csv и LOCAL_PRIVATE_вопросы.csv, проверьте эталоны и поставьте verified = да.')
        print('Инструкция: ИНСТРУКЦИЯ_ПРОВЕРКА_АРХИВА.md. До подтверждения автоматически предложенные значения не считаются правильными.')
        print('Файл с вопросами содержит данные писем. Не отправляйте его за пределы компании.')
    elif choice=='2':
        folder=choose_folder(root);provider=connect()
        endpoint=prompt('Адрес LM Studio','http://127.0.0.1:1234/v1')
        model=prompt('Точное имя загруженной модели','qwen3.5-9b')
        print('Используется один ограниченный снимок почты; данные писем не записываются в Word.')
        result=run_plan(provider,ExchangeSearch(provider),folder,ask_model,endpoint,model)
        print('Выполнено сценариев:',len(result['results']))
        print('Файл отчёта:',folder/'ОТЧЁТ_без_содержимого_писем.docx')
        print('Локальная разметка:',folder/'LOCAL_PRIVATE_разметка.csv')
        print('В столбце verdict можно указать верно, неверно или неясно; затем выберите пункт 3.')
        print('Вложения в снимке ограничены: попыток',result['cache_attempted'],', недоступных',result['cache_unavailable'])
    elif choice=='3':
        folder=choose_folder(root);rows=update_report(folder)
        print('Обновлён отчёт для сценариев:',len(rows))
        print('Файл отчёта:',folder/'ОТЧЁТ_без_содержимого_писем.docx')
    elif choice=='4':
        from signature_cleanup import candidates, apply
        folder=Path(prompt('Полный путь к папке вложений агента')).expanduser()
        if not folder.is_dir():raise ValueError('Папка вложений не найдена.')
        provider=connect();scan=ExchangeSearch(provider).scan(limit=500)
        matches=candidates(folder,provider,scan)
        print(f'Просмотрено писем: {len(scan.messages)}; найдено старых изображений подписи: {len(matches)}.')
        if not scan.complete:print('Просмотрена только часть ящика: проверка охватывает не все ранее сохранённые файлы.')
        print('Файлы и письма не удаляются. Найденные картинки будут исключены из обычного локального каталога.')
        if matches and prompt('Применить отметки и обновить каталог? Введите да','нет').casefold()=='да':
            print('Исключено из активного каталога:',apply(folder,matches))
    else:raise ValueError('Выберите 1, 2, 3 или 4.')


if __name__=='__main__':
    try:main()
    except KeyboardInterrupt:
        print('\nОперация остановлена. Возможно, часть локальных файлов уже сохранена.');sys.exit(130)
    except Exception as error:
        print('\nОшибка:',str(error));sys.exit(1)

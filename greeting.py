"""Compose greetings from an explicit contact field, never from mail history."""
import re


def without_greeting(text):
    text = text.strip()
    # Remove only the greeting and an explicit title-cased address. Never consume
    # the rest of the sentence merely because it follows a greeting comma.
    greeting = (r'(?:здравствуйте|здравствуй|приветствую|привет|добрый\s+(?:день|вечер)|доброе\s+утро|'
                r'доброго\s+(?:дня|вечера|времени\s+суток)|доброй\s+ночи|'
                r'уважаем(?:ый|ая|ые)|дорог(?:ой|ая|ие)|hello|hi|dear|good\s+(?:morning|afternoon|evening))')
    for _ in range(4):
        match = re.match(r'^'+greeting+r'\b', text, re.I)
        if match:
            rest=text[match.end():]
            if re.match(r'^[ \t]*[!.\n]',rest):
                text=re.sub(r'^[ \t]*[!.\n][ \t\n]*','',rest,count=1)
                continue
            rest=re.sub(r'^[ \t]*[,;:]?[ \t]*','',rest,count=1)
            # Generic roles after "Уважаемый" are addresses too, even when
            # written in lowercase. Do not remove ordinary sentence openings.
            if re.match(r'(?i)^уважаем|^дорог', match.group()):
                role=re.match(r'(?i)^(?:партн[её]р(?:ы|а|у|ам)?|коллег(?:а|и|ам)?|господ(?:ин|а|ам)?|клиент(?:ы|а|ам)?)[ \t]*[,!;:.][ \t\n]*',rest)
                if role:
                    text=rest[role.end():]
                    continue
            address=re.match(r'^(?:[А-ЯЁA-Z][а-яёa-z-]+[ \t]*){1,3}[,!;:.][ \t\n]*',rest)
            text=rest[address.end():] if address else rest
            continue
        # Name before greeting: "Иван, добрый день!".
        match = re.match(r'^(?:[А-ЯЁA-Z][а-яёa-z-]+[ \t]*){1,3},[ \t]*(?i:здравствуйте|добрый\s+день|hello)\b[ \t]*[,!.:;]?[ \t\n]*', text)
        if match:
            text = text[match.end():].lstrip()
            continue
        # A standalone address line: "Иван Петрович,".
        match = re.match(r'^(?:[А-ЯЁA-Z][а-яёa-z-]+[ \t]*){1,3},[ \t]*(?:\n|$)\s*', text)
        if match:
            text = text[match.end():].lstrip()
            continue
        break
    return text


def without_signature(text, request=''):
    text = re.split(r'(?:^|\n)\s*(?:С уважением|С наилучшими пожеланиями|Best regards|Kind regards|Regards)[,!.:\s]',
                    text, maxsplit=1, flags=re.I)[0].strip()
    # A bare department name on its own final paragraph is often an invented
    # signature. Preserve it only when the user supplied the same wording.
    match = re.search(r'\n[ \t]*\n[ \t]*((?:администрация|отдел\s+[а-яёa-z -]+|бухгалтерия|дирекция))[ \t.]*$', text, re.I)
    if match and match.group(1).casefold() not in request.casefold():
        text = text[:match.start()].strip()
    return text


def compose_body(text, salutation='', request=''):
    body = without_signature(without_greeting(text), request)
    if not body:
        raise ValueError('Модель вернула только приветствие без текста письма. Повторите подготовку.')
    # Fail closed on an unrecognised personal address, rather than keeping a guess.
    address = re.match(r'^((?:[А-ЯЁA-Z][а-яёa-z-]+[ \t]+){0,2}[А-ЯЁA-Z][а-яёa-z-]+),', body)
    prose_openers = {'сообщаю', 'подтверждаю', 'уведомляю', 'пожалуйста', 'коллеги', 'друзья',
                     'напоминаю', 'отмечу', 'благодарю', 'спасибо', 'надеюсь', 'считаю',
                     'уточняю', 'направляю', 'пишу', 'прошу', 'просим', 'полагаю', 'заранее',
                     'действительно', 'итак', 'кстати', 'please', 'firstly', 'finally'}
    first_word = address.group(1).split()[0].casefold() if address else ''
    prose_verb = re.match(r'^(?:информир|сообщ|уведомл|направл|подтвержд|прилаг|напомина|обраща|благодар)', first_word)
    if address and first_word not in prose_openers and not prose_verb:
        raise ValueError('Модель добавила неподтверждённое обращение. Повторите подготовку без имени.')
    russian = not request or bool(re.search('[а-яё]', request, re.I))
    greeting = ('Здравствуйте' if russian else 'Hello') + (', '+salutation if salutation else '') + '!'
    return greeting+'\n\n'+body

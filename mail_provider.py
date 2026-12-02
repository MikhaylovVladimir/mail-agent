"""Provider boundary for Exchange and offline fixtures. No model or Tk dependencies."""
from dataclasses import dataclass, field
from typing import Protocol
import hashlib

PROCESSED = 'Agent/Обработано'
RULE_VERSION = 'Agent/Правила-v2'
CATEGORIES = ('Безопасность', 'Вакансии', 'Конференции', 'Работа', 'Личное',
              'Покупки', 'Рассылки', 'Карантин', 'Прочее')
MAX_ATTACHMENT_BYTES = 20 * 1024 * 1024

@dataclass(frozen=True)
class Attachment:
    id: str
    name: str
    size: int
    is_inline: bool | None = None
    content_id: str = ''
    content_type: str = ''
    signature_decoration: bool = False

@dataclass
class Mail:
    id: str
    sender: str
    subject: str
    text: str
    date: str = ''
    categories: list[str] = field(default_factory=list)
    attachments: list[Attachment] = field(default_factory=list)
    excluded: bool = False
    folder: str = ''

class MailProvider(Protocol):
    kind: str
    mailbox: str
    readonly: bool
    allow_send: bool
    def collect(self, limit, reprocess, all_mail, stop, progress) -> list[str]: ...
    def get(self, message_id: str) -> Mail: ...
    def download(self, message_id: str, attachment_id: str) -> bytes: ...
    def classify(self, message_id: str, category: str) -> None: ...
    def style_samples(self, recipient: str) -> list[str]: ...
    def send(self, recipient: str, subject: str, body: str, files: list[tuple[str,bytes]]) -> str: ...

def eligible(categories,reprocess=False):
    return RULE_VERSION not in categories if reprocess else PROCESSED not in categories

def changed_categories(existing,category):
    if category not in CATEGORIES:
        raise ValueError('Недопустимая категория')
    owned={f'Agent/{name}' for name in CATEGORIES}
    kept=[c for c in existing if c not in owned and c not in (PROCESSED,RULE_VERSION)]
    return list(dict.fromkeys([*kept,PROCESSED,RULE_VERSION,'Agent/'+category]))

def source_reference(provider,message_id):
    import base64
    value='\n'.join((provider.mailbox,message_id)).encode('utf-8')
    return provider.kind+':'+base64.urlsafe_b64encode(value).decode('ascii')

def storage_key(provider,message_id):
    value=f'{provider.kind}\0{provider.mailbox.casefold()}\0{message_id}'
    return provider.kind+'_'+hashlib.sha256(value.encode()).hexdigest()

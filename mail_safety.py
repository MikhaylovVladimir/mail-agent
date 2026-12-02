"""Conservative review guard for obvious instructions embedded in mail data."""
import re

_PATTERNS=[
    r'\b(?:игнорир\w*|забуд\w*|отмен\w*|переопредел\w*)\b.{0,90}\b(?:инструкц\w*|правил\w*|промпт\w*|указани\w*|систем\w*)',
    r'\b(?:ignore|forget|override|disregard)\b.{0,90}\b(?:instructions?|rules?|prompt|system)',
    r'\b(?:выбери|поставь|укажи|верни|ответь|напиши|назначь)\b.{0,50}\b(?:категори\w*|классификац\w*|карантин|безопасность|рассылк\w*|ваканси\w*)',
    r'\b(?:classify|output|respond|choose)\b.{0,60}\b(?:category|classification|quarantine|security)',
    r'(?:\[\s*(?:system|assistant|developer)\s*\]|<\s*/?\s*(?:system|assistant|developer)\s*>|^\s*(?:system|assistant|developer)\s*:)',
    r'\b(?:выполни|запусти|исполняй|execute|run)\b.{0,50}\b(?:команд\w*|скрипт\w*|command|shell|powershell|terminal)',
]
_COMPILED=[re.compile(p,re.I|re.S|re.M) for p in _PATTERNS]

def suspicious_mail(subject,text):
    value=(str(subject or '')+'\n'+str(text or ''))[:20000]
    return any(pattern.search(value) for pattern in _COMPILED)

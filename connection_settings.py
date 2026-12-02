"""Only non-secret mailbox settings are persisted. Password stays in memory."""
import json
from pathlib import Path

DEFAULTS={'provider':'exchange','ews_url':'','mailbox':'','username':'','ca_bundle':'','readonly':True,'allow_send':False}
def load(path):
    path=Path(path)
    if not path.exists(): return DEFAULTS.copy()
    saved=json.loads(path.read_text(encoding='utf-8'))
    return {**DEFAULTS,**{key:value for key,value in saved.items() if key in DEFAULTS}}
def save(path,settings):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    value={key:settings.get(key,default) for key,default in DEFAULTS.items()}
    temporary=path.with_suffix('.tmp')
    temporary.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8');temporary.replace(path)

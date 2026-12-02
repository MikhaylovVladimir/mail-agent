"""Mark previously indexed EWS signature images; never delete files."""
import hashlib
import json
from pathlib import Path

from catalog import Catalog
from mail_provider import storage_key


def candidates(root, provider, scan):
    root=Path(root).expanduser().resolve()
    found=[]
    for mail in scan.messages:
        directory=root/storage_key(provider,mail.id)
        sidecar=directory/'.source.json'
        if not sidecar.is_file() or not sidecar.resolve().is_relative_to(root):
            continue
        try:
            raw=sidecar.read_bytes();sources=json.loads(raw.decode('utf-8'))
        except (OSError,ValueError):
            continue
        if not isinstance(sources,dict):continue
        for number,item in enumerate(mail.attachments):
            if not item.signature_decoration:continue
            safe120=''.join(c if c.isalnum() or c in ' ._-' else '_' for c in item.name).strip(' .')[:120] or 'attachment'
            safe150=''.join(c if c.isalnum() or c in ' ._-' else '_' for c in item.name).strip(' .')[:150] or 'attachment'
            names=[hashlib.sha256(item.id.encode('utf-8')).hexdigest()[:16]+'_'+safe120,f'{number}_{safe150}']
            for name in names:
                meta=sources.get(name);path=directory/name
                if (isinstance(meta,dict) and meta.get('provider')==provider.kind
                        and str(meta.get('mailbox','')).casefold()==provider.mailbox.casefold()
                        and meta.get('remote_id')==mail.id and meta.get('filename')==item.name
                        and meta.get('signature_decoration') is not True and path.is_file()
                        and path.resolve().is_relative_to(root)):
                    found.append((sidecar,name,hashlib.sha256(raw).hexdigest()))
    return list(dict.fromkeys(found))


def apply(root, matches):
    root=Path(root).expanduser().resolve()
    grouped={}
    for path,name,digest in matches:
        path=Path(path)
        if path.name!='.source.json' or not path.resolve().is_relative_to(root):
            raise ValueError('Небезопасный путь к метаданным.')
        group=grouped.setdefault(path,{'digest':digest,'names':[]})
        if group['digest']!=digest:raise ValueError('Метаданные изменились; повторите поиск.')
        group['names'].append(name)
    count=0
    for path,group in grouped.items():
        raw=path.read_bytes()
        if hashlib.sha256(raw).hexdigest()!=group['digest']:
            raise ValueError('Метаданные изменились; повторите поиск.')
        sources=json.loads(raw.decode('utf-8'))
        backup=path.parent/'.source.before-signature.json'
        if not backup.exists():backup.write_bytes(raw)
        for name in group['names']:
            sources[name]['signature_decoration']=True;count+=1
        temporary=path.with_suffix('.signature.tmp')
        temporary.write_text(json.dumps(sources,ensure_ascii=False),encoding='utf-8')
        temporary.replace(path)
    Catalog(root).scan()
    return count

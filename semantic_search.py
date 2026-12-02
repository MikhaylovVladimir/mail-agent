"""Optional, bounded local semantic suggestions; scores are not probabilities."""
import json,math,os,urllib.parse,urllib.request,urllib.error

LIMIT=50
THRESHOLD=0.72
MIN_MARGIN=0.04
DEFAULT_MODEL='text-embedding-user-bge-m3'
FALLBACK_MODEL='text-embedding-nomic-embed-text-v1.5'
BGE_THRESHOLD=0.58

def similar_messages(endpoint,query,messages,embedding_model=None,attachment_texts=None):
    url=urllib.parse.urlsplit(endpoint)
    if url.scheme!='http' or url.hostname not in {'127.0.0.1','localhost','::1'}:
        raise ValueError('Смысловой поиск доступен только через локальную модель.')
    configured=embedding_model or os.getenv('MAIL_EMBED_MODEL')
    model=configured or DEFAULT_MODEL
    candidates=messages[:LIMIT]
    if not candidates:return [],False
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self,*args,**kwargs):return None
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
    def embed(model):
        texts=[('search_document: ' if 'nomic' in model.casefold() else '')+
               (str(mail.subject or '')+'\n'+str(mail.text or '')[:1200]+'\n'+' '.join(a.name for a in mail.attachments)+'\n'+str((attachment_texts or {}).get(getattr(mail,'id',None),''))[:1200]) for mail in candidates]
        query_text=('search_query: ' if 'nomic' in model.casefold() else '')+query
        body=json.dumps({'model':model,'input':[query_text,*texts]}).encode('utf-8')
        request=urllib.request.Request(endpoint.rstrip('/')+'/embeddings',data=body,headers={'Content-Type':'application/json'})
        with opener.open(request,timeout=45) as response: return json.load(response)
    try: payload=embed(model)
    except urllib.error.HTTPError as error:
        if configured or error.code not in (400,404):raise
        model=FALLBACK_MODEL
        payload=embed(model)
    rows=payload.get('data',[])
    if not isinstance(rows,list) or len(rows)!=len(candidates)+1:raise ValueError('Неполный ответ модели эмбеддингов.')
    rows=sorted(rows,key=lambda row:row.get('index',-1))
    if [row.get('index') for row in rows]!=list(range(len(rows))):raise ValueError('Некорректный порядок векторов.')
    vectors=[row.get('embedding') for row in rows]
    dimension=len(vectors[0]) if isinstance(vectors[0],list) else 0
    if not dimension or any(not isinstance(v,list) or len(v)!=dimension or any(not isinstance(x,(int,float)) or not math.isfinite(x) for x in v) for v in vectors):
        raise ValueError('Некорректные векторы.')
    def cosine(a,b):
        denominator=math.sqrt(sum(x*x for x in a)*sum(x*x for x in b))
        return sum(x*y for x,y in zip(a,b))/denominator if denominator else 0
    matches=[(mail,cosine(vectors[0],vector)) for mail,vector in zip(candidates,vectors[1:])]
    matches.sort(key=lambda pair:pair[1],reverse=True)
    # Close matches remain candidates, never an automatically selected answer.
    threshold=BGE_THRESHOLD if 'bge-m3' in model.casefold() else THRESHOLD
    if not matches or matches[0][1]<threshold:return [],len(messages)>LIMIT
    if 'bge-m3' not in model.casefold() and len(matches)>1 and matches[0][1]-matches[1][1]<MIN_MARGIN:
        return [],len(messages)>LIMIT
    return [(mail,score) for mail,score in matches[:3]
            if score>=threshold and matches[0][1]-score<MIN_MARGIN],len(messages)>LIMIT

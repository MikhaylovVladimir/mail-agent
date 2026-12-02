"""Identify only high-confidence decorative signature pictures in Exchange.

Inline alone is not enough: business screenshots are often inline too. Unknown
or ambiguous items are retained. Nothing in this module deletes stored files.
"""
import mimetypes
import re
from html.parser import HTMLParser
from urllib.parse import unquote
from mail_provider import Attachment

SIGNOFF = re.compile(r'\b(?:с\s+уважением|с\s+наилучшими\s+пожеланиями|best\s+regards|kind\s+regards)\b', re.I)
DECORATIVE_NAME = re.compile(r'^(?:image\d{1,4}|logo(?:type)?(?:[-_ ]\w+)?|логотип(?:[-_ ]\w+)?|icon(?:[-_ ]\w+)?|иконка(?:[-_ ]\w+)?|social(?:[-_ ]\w+)?)\.(?:png|jpe?g|gif|webp|bmp)$', re.I)
MAX_DECOR_BYTES = 128*1024


class SignatureImages(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tail = ''
        self.signature = False
        self.ids = set()

    def handle_data(self, data):
        self.tail = (self.tail+' '+data)[-300:]
        if SIGNOFF.search(' '.join(self.tail.split())):
            self.signature = True

    def handle_starttag(self, tag, attrs):
        if tag.casefold() != 'img' or not self.signature:
            return
        source = dict(attrs).get('src','') or ''
        if source.casefold().startswith('cid:'):
            self.ids.add(unquote(source[4:]).strip().strip('<>').casefold())


def normalize_content_id(value):
    return str(value or '').strip().strip('<>').casefold()


def exchange_attachments(item, file_attachment_class):
    """Extract metadata and classify only obvious decorative signature images."""
    parser = SignatureImages()
    try:
        parser.feed(str(getattr(item,'body','') or ''))
    except Exception:
        parser.ids.clear()
    result=[]
    for part in getattr(item,'attachments',None) or []:
        if not isinstance(part,file_attachment_class):
            continue
        attachment_id=getattr(getattr(part,'attachment_id',None),'id',None)
        if not attachment_id:
            continue
        name=getattr(part,'name',None) or 'attachment'
        size=getattr(part,'size',None) or 0
        raw_inline=getattr(part,'is_inline',None)
        inline=raw_inline if isinstance(raw_inline,bool) else None
        cid=str(getattr(part,'content_id',None) or '')
        mime=str(getattr(part,'content_type',None) or mimetypes.guess_type(name)[0] or '')
        is_decoration=(inline is True and 0 < size <= MAX_DECOR_BYTES and mime.casefold().startswith('image/')
                       and bool(DECORATIVE_NAME.fullmatch(name)) and bool(cid)
                       and normalize_content_id(cid) in parser.ids)
        result.append(Attachment(attachment_id,name,size,inline,cid,mime,bool(is_decoration)))
    return result


def includes_signature_assets(query):
    return bool(re.search(r'\b(?:лого\w*|логотип\w*|подпис\w*|икон\w*|знач\w*|logo\w*|signature\w*)\b',query,re.I))

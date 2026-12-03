"""Hash-bound local page images for the verified free TokenHarbor vision route.

Provider modality references checked 2026-12-03:
https://tokenharbor.ai/models/deepseek-v4.1-flash:free
https://tokenharbor.ai/models/mimo-v2.6-flash:free
No URL fetch, paid route, arbitrary file or stringified image substitute.
"""
import base64
import hashlib
import json
from pathlib import Path

MAX_BYTES=4*1024*1024
VISION_MODELS={'deepseek-v4.1-flash:free','mimo-v2.6-flash:free'}


def validate_model(base,model):
    from account_cycles import is_tokenharbor_free
    if not is_tokenharbor_free(base,model) or model not in VISION_MODELS:
        raise ValueError('Images require a verified free TokenHarbor text,image model')
    return True


def build_content(root,images,text):
    import fitz
    root=Path(root).resolve()
    if not isinstance(images,list) or not images or len(images)>2 or not isinstance(text,str):
        raise ValueError('One or two exact local page images and intact text are required')
    content=[{'type':'text','text':text}]
    for row in images:
        if not isinstance(row,dict):raise ValueError('Invalid local image descriptor')
        name=row.get('path','')
        if not isinstance(name,str) or '://' in name:raise ValueError('Remote image URLs are forbidden')
        relative=Path(name);path=(root/relative).resolve()
        if relative.is_absolute() or '..' in relative.parts or not path.is_relative_to(root) or not path.is_file():
            raise ValueError('Image path escapes the bound run root')
        data=path.read_bytes()
        if hashlib.sha256(data).hexdigest()!=row.get('sha256'):raise ValueError('Bound page image hash changed')
        if data.startswith(b'\x89PNG\r\n\x1a\n'):mime='image/png'
        elif data.startswith(b'\xff\xd8\xff'):mime='image/jpeg'
        else:raise ValueError('Only rendered PNG/JPEG page images are permitted')
        try:pix=fitz.Pixmap(data)
        except Exception as exc:raise ValueError('Page image cannot be decoded') from exc
        if pix.width!=row.get('width') or pix.height!=row.get('height') or not row.get('page_id'):
            raise ValueError('Bound page image dimensions or page ID changed')
        content.append({'type':'image_url','image_url':{'url':'data:'+mime+';base64,'+base64.b64encode(data).decode('ascii'),'detail':'high'}})
    if len(json.dumps(content,ensure_ascii=False).encode('utf-8'))>MAX_BYTES-4096:
        raise ValueError('Intact multimodal request exceeds 4 MiB; no image was truncated')
    return content


def user_content(api,text,model):
    attached=getattr(api,'_reviewforge_vision',None)
    if attached is None:return text
    validate_model(api.base,model)
    if getattr(api,'providers',[]):raise ValueError('Vision cannot route to an unverified provider fallback')
    if attached.get('text_sha256')!=hashlib.sha256(text.encode('utf-8')).hexdigest():
        raise ValueError('Vision text envelope changed before native HTTP')
    return attached['content']

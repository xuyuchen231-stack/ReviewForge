"""Bind a changed scientific drawing to its existing passage-review request."""
import hashlib
import re
from pathlib import Path


def drawing_context(evidence,candidate):
    import fitz
    result=[];known={s['citekey'] for s in evidence['studies']}
    for figure in evidence.get('scientific_figures',[]):
        name=figure.get('path','');relative=Path(name)
        if not name or relative.is_absolute() or '..' in relative.parts:raise ValueError('Invalid portable scientific figure path')
        if name not in candidate:continue
        path=Path(figure.get('file',''))
        if (path.suffix.lower()!='.pdf' or not path.is_file() or
            hashlib.sha256(path.read_bytes()).hexdigest()!=figure.get('sha256')):
            raise ValueError('Bound scientific figure changed: '+name)
        keys=figure.get('source_keys',[])
        if not keys or set(keys)-known:raise ValueError('Scientific figure lacks actual evidence source identities')
        panels=figure.get('panels',[])
        if (not isinstance(figure.get('scientific_description'),str) or not figure['scientific_description'].strip()
            or not panels or any(not isinstance(p,dict) or not p.get('id') or not p.get('source_keys')
                                or set(p['source_keys'])-set(keys) for p in panels)):
            raise ValueError('Scientific drawing needs its actual panel meanings and source mapping')
        with fitz.open(path) as document:
            if not 1<=len(document)<=4:raise ValueError('A scientific figure must be a bounded actual PDF asset')
            text='\n'.join(page.get_text() for page in document)
        result.append({'path':name,'sha256':figure['sha256'],'source_keys':keys,'panels':panels,
            'scientific_description':figure['scientific_description'],'rendered_text':text,
            'visual_inspection_claimed':False,
            'instruction':'Review the actual bound drawing labels, equations and declared panel/arrow meanings against the supplied primary evidence in this same existing changed-target review. Do not infer pixel inspection or scientific approval from successful rendering. Final page-image inspection is a separate layout check.'})
    return result

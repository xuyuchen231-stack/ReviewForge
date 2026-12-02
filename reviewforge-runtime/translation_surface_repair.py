"""Source-bound prose checks and unaccepted, lossless surface corrections.

These helpers grant neither calls nor approval. Historical receipt authentication
keeps its original structural contract; the current workflow separately audits
these findings and independently reviews any corrected candidate.
"""
import re

from translation_pipeline import (TOKEN, MIXED_ABBREVIATIONS,
                                  PROSE_HEADINGS, SCIENTIFIC_NAMES)

WORD=re.compile(r'(?<![A-Za-z])[A-Za-z]+(?:-[A-Za-z]+)*(?![A-Za-z])')
ORDINARY=frozenset('''the and but not only rather than this these those that such
some each both neither either also for was were are is be been has have had with
from under where when which while without within between because therefore
however although despite until imposed assumed specified given underlying
corresponding measured observed predicted fitted retained independent unknown
unavailable unchanged consistent estimated normalized actual illustrative
formulation figure table method methods result results conclusion conclusions
model models data study studies training validation prediction'''.split())
LATIN_IDENTIFIERS=('in vitro','in vivo','in silico','et al','a priori','de novo',
                   'vice versa','fed-batch','batch-to-batch','in situ','ex vivo',
                   'proof-of-concept','leave-one-out','leave-one-batch-out')
TECHNICAL_IDENTIFIERS=frozenset({'arXiv','dFBA','pFBA','iFBA','rFBA','ecc'})
COUNTS={'one':('一组',),'two':('两组','二组'),'three':('三组',),
        'four':('四组',),'five':('五组',),'six':('六组',),'seven':('七组',),
        'eight':('八组',),'nine':('九组',),'ten':('十组',)}


def _present(word,source):
    return bool(re.search(r'(?<![A-Za-z])'+re.escape(word)+r'(?![A-Za-z])',source))


def detect_residual_prose(source,candidate):
    """Return isolated ordinary English left in Chinese, never translation edits.

    Exact source-present names, scientific identifiers, acronyms and conventional
    Latin expressions remain identifiers. Unknown ordinary prose is reported for
    the existing bounded repair route rather than guessed from a dictionary.
    """
    if not isinstance(source,str) or not isinstance(candidate,str):return []
    source=TOKEN.sub(' ',source)
    view=TOKEN.sub(lambda match:' '*len(match.group()),candidate)
    if not re.search(r'[\u3400-\u9fff]',view):return []
    spans=[]
    for phrase in LATIN_IDENTIFIERS:
        pattern=r'(?<![A-Za-z])'+re.escape(phrase)+r'(?![A-Za-z])'
        if re.search(pattern,source,re.I):
            spans.extend(m.span() for m in re.finditer(pattern,view,re.I))
    for match in SCIENTIFIC_NAMES.finditer(view):
        if _present(match.group(),source):spans.append(match.span())
    for match in re.finditer(r'(?<![A-Za-z])(?:Penicillium|Alcaligenes)\s+[a-z][a-z-]+(?![A-Za-z])',view):
        if _present(match.group(),source):spans.append(match.span())
    for match in re.finditer(r'(?<![A-Za-z])(?:von|van|de|del|da|dos)\s+[A-Z][A-Za-z-]+',view):
        if _present(match.group(),source):spans.append(match.span())
    for a,b in spans:view=view[:a]+' '*(b-a)+view[b:]
    findings=[]
    for match in WORD.finditer(view):
        word=match.group();lower=word.lower()
        if len(word)<3 and lower not in ORDINARY:continue
        ordinary=lower in ORDINARY or word.upper() in PROSE_HEADINGS
        if not ordinary:
            if word in MIXED_ABBREVIATIONS and _present(word,source):continue
            if word in TECHNICAL_IDENTIFIERS and re.search(r'(?<![A-Za-z])'+re.escape(word)+r'(?![A-Za-z])',source,re.I):continue
            # Acronyms are identifiers even when their expansion is in prose or
            # protected mathematics. Metric/symbol checks and independent review
            # remain responsible for whether that identifier is scientifically right.
            if word.isupper() and 2<=len(word)<=10:continue
            if word[0].isupper() and _present(word,source):continue
        findings.append({'word':word,'start':match.start(),'end':match.end(),
                         'reason':'Ordinary English prose remains inside Chinese translation'})
    return findings


def repair_surface_prose(unit,candidate):
    """Return narrow source-proved edits; result is still unaccepted prose."""
    source=unit.get('source','')
    if (not isinstance(candidate,str) or not isinstance(source,str)
            or TOKEN.findall(source)!=TOKEN.findall(candidate)):
        return candidate,[]
    edits=[]
    # This is a modifier of a stated assumption, not an interchangeable synonym
    # for measured, observed or estimated viability. Keep that boundary exact.
    pattern=r'(?<![A-Za-z])imposed(?![A-Za-z])\s*(?=活性分数)'
    if (len(re.findall(r'\bimposed\s+viable\s+fraction\b',source,re.I))==1
            and len(re.findall(pattern,candidate))==1):
        before=candidate
        candidate=re.sub(r'([\u3400-\u9fff])\s+(?=imposed(?![A-Za-z])\s*活性分数)',r'\1',candidate,count=1)
        candidate=re.sub(pattern,'预设的',candidate,count=1)
        edits.append({'kind':'source_bound_residual_modifier','before':before,
                      'after':candidate,'count':1,'accepted':False})
    # Chinese places the experiment quantifier before its immutable DS number.
    # Moving only that already translated, source-matching quantifier restores
    # the prose boundary without moving any atom or changing a quantity.
    tokens=TOKEN.findall(source);original=TOKEN.split(source);parts=TOKEN.split(candidate)
    for n,token in enumerate(tokens):
        match=re.search(r'\b('+'|'.join(COUNTS)+r')\s+DS\s*$',original[n],re.I)
        if not match or not re.match(r'\s+experiments\b',original[n+1]):continue
        if parts[n].strip()!='DS':continue
        saved=unit.get('saved',[]);index=int(token[9:15])
        value=saved[index] if index<len(saved) else None
        if value is None:
            values=[atom.get('value') for atom in unit.get('atoms',[]) if atom.get('original')==token]
            value=values[0] if len(values)==1 else None
        if not isinstance(value,str) or not re.fullmatch(r'\d+',value):continue
        for count in COUNTS[match.group(1).lower()]:
            prefix=re.match(r'\s*'+re.escape(count)+r'(?=实验)',parts[n+1])
            if not prefix:continue
            before=''.join(part+(tokens[i] if i<len(tokens) else '') for i,part in enumerate(parts))
            parts[n]=parts[n].replace('DS',count+'DS',1)
            # Keep the original boundary spacing and remove only the quantifier.
            parts[n+1]=parts[n+1][:prefix.start()]+re.sub(re.escape(count),'',prefix.group(),count=1)+parts[n+1][prefix.end():]
            after=''.join(part+(tokens[i] if i<len(tokens) else '') for i,part in enumerate(parts))
            edits.append({'kind':'source_bound_dataset_quantifier','before':before,
                          'after':after,'count':1,'dataset_token':token,'accepted':False})
            break
    candidate=''.join(part+(tokens[i] if i<len(tokens) else '') for i,part in enumerate(parts))
    if TOKEN.findall(candidate)!=tokens:raise ValueError('Surface correction changed protected atoms')
    return candidate,edits

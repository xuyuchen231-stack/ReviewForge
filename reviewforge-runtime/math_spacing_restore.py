"""Restore original display math for one narrowly proved whitespace-only drift.

This is lexical restoration, never algebraic equivalence or scientific approval.
All braced groups are opaque, even mathematical groups, to preserve text/labels.
"""
import hashlib,re

DISPLAY=re.compile(r'\\begin\{(?P<name>equation\*?|align\*?|gather\*?)\}.*?\\end\{(?P=name)\}',re.S)
TAG=re.compile(r'\\(?:begin|end)\{(?:equation\*?|align\*?|gather\*?)\}')
OPAQUE={'mbox','hbox','vbox','url','href','path','nolinkurl','operatorname','label','tag'}
UNSUPPORTED={'catcode','def','gdef','edef','xdef','newcommand','renewcommand','providecommand','let','futurelet','obeyspaces','scantokens'}

def _blocks(text):
    result=list(DISPLAY.finditer(text))
    return result if len(TAG.findall(text))==2*len(result) else None

def _signature(text):
    result=[];i=0;depth=0
    while i<len(text):
        char=text[i]
        if char=='%':
            end=text.find('\n',i)
            end=len(text) if end<0 else end
            result.append(text[i:end]);i=end;continue
        if char=='\\':
            if i+1==len(text):return None
            word=re.match(r'\\([A-Za-z]+)',text[i:])
            if word:
                name=word.group(1);end=i+len(word.group())
                if name in UNSUPPORTED:return None
                if name=='verb':
                    if end<len(text) and text[end]=='*':end+=1
                    if end==len(text) or text[end].isspace():return None
                    stop=text.find(text[end],end+1)
                    if stop<0 or '\n' in text[end:stop]:return None
                    result.append(text[i:stop+1]);i=stop+1;continue
                if name.startswith('text') or name in OPAQUE:
                    arg=end
                    if name in ('operatorname','tag') and arg<len(text) and text[arg]=='*':arg+=1
                    while arg<len(text) and text[arg]==' ':arg+=1
                    if arg==len(text) or text[arg]!='{':return None
                result.append(text[i:end]);i=end;continue
            token=text[i:i+2];result.append(token);i+=2
            if depth==0 and token in (r'\,',r'\;',r'\:',r'\!'):
                while i<len(text) and text[i]==' ':i+=1
            continue
        if char=='{':depth+=1
        elif char=='}':
            depth-=1
            if depth<0:return None
        result.append(char);i+=1
    return ''.join(result) if depth==0 else None

def restore_protected_math_spacing(original,candidate):
    """Copy original environments only when every display signature matches."""
    before=_blocks(original);after=_blocks(candidate)
    receipt={'status':'UNCHANGED','restored_environments':0,'model_calls':0,
             'scope':'ASCII spaces immediately after explicit math spacing controls, outside all braced/text/verbatim content'}
    if before is None or after is None or [m.group('name') for m in before]!=[m.group('name') for m in after]:
        return candidate,{**receipt,'status':'REFUSED','reason':'missing_extra_or_reordered_math_environment'}
    signatures=[]
    for a,b in zip(before,after):
        sa=_signature(a.group());sb=_signature(b.group())
        if sa is None or sb is None or sa!=sb:
            return candidate,{**receipt,'status':'REFUSED','reason':'non_spacing_or_unsupported_math_difference'}
        signatures.append(hashlib.sha256(sa.encode('utf-8')).hexdigest())
    changed=[(a,b) for a,b in zip(before,after) if a.group()!=b.group()]
    if not changed:return candidate,receipt
    revised=candidate
    for a,b in reversed(changed):revised=revised[:b.start()]+a.group()+revised[b.end():]
    restored=_blocks(revised)
    if (restored is None or [m.group() for m in restored]!=[m.group() for m in before]
        or DISPLAY.sub('<MATH>',candidate)!=DISPLAY.sub('<MATH>',revised)):
        raise ValueError('Math restoration postcondition failed; no candidate may be accepted')
    return revised,{**receipt,'status':'RESTORED','restored_environments':len(changed),
                    'math_signature_sha256':signatures,
                    'original_sha256':hashlib.sha256(original.encode('utf-8')).hexdigest(),
                    'raw_candidate_sha256':hashlib.sha256(candidate.encode('utf-8')).hexdigest(),
                    'restored_candidate_sha256':hashlib.sha256(revised.encode('utf-8')).hexdigest()}

"""Checkpointed prose translation with immutable TeX tokens; no English fallback."""
import hashlib
import json
import re
import time
from collections import Counter
from pathlib import Path
from contextvars import ContextVar

from reviewforge import atomic_json

DOCUMENT_AUTHOR_NAMES=ContextVar('document_author_names',default=frozenset())


def document_author_names(tex):
    result=set()
    for entry in re.split(r'\\bibitem(?:\[[^\]]*\])?\{[^}]+\}',tex)[1:]:
        result.update(m.group().lower() for m in re.finditer(r'(?:(?:von|van|de|del|da|dos)\s+)?[A-Z][A-Za-z-]+(?=,\s*[A-Z]\.)',entry[:400]))
    return frozenset(result)


class TranslationError(ValueError):
    pass


def translation_cache_path(directory,digest):
    directory=Path(directory)
    legacy=directory/(digest+'.json')
    path=legacy if legacy.exists() else directory/(digest[:24]+'.json')
    if path.exists() and json.loads(path.read_text(encoding='utf-8')).get('source_sha256')!=digest:
        raise TranslationError('Translation cache hash binding mismatch')
    return path


TOKEN = re.compile(r'RFPROTECT\d{6}TOKEN')
# Keep scientific/programmatic environments opaque. Captions and table prose outside
# these environments remain translatable. Embedded TikZ labels require separate editing.
OPAQUE = re.compile(
    r'\\begin\{(equation\*?|eqnarray\*?|align\*?|gather\*?|multline\*?|displaymath|math|'
    r'tikzpicture|verbatim\*?|lstlisting|thebibliography)\}.*?\\end\{\1\}'
    r'|\\\[.*?\\\]|\\\(.*?\\\)|(?<!\\)\$\$.*?(?<!\\)\$\$|(?<!\\)\$.*?(?<!\\)\$', re.S)
COMMAND = re.compile(r'\\([A-Za-z]+\*?|.)', re.S)
# Scientific organism names are identifiers, including when italicized. Keep
# this explicit rather than treating every capitalized/italic English word as one.
_SCIENTIFIC_NAMES=('Clostridium autoethanogenum','C. autoethanogenum','Xanthophyllomyces dendrorhous','X. dendrorhous','Ralstonia eutropha','R. eutropha','Cupriavidus necator','C. necator','Pichia pastoris','P. pastoris','Komagataella phaffii','K. phaffii','Escherichia coli','E. coli','Saccharomyces cerevisiae','S. cerevisiae','Bacillus subtilis','B. subtilis','Corynebacterium glutamicum','C. glutamicum','Aspergillus niger','A. niger','Yarrowia lipolytica','Y. lipolytica','Pseudomonas putida','P. putida','Pichia','Komagataella','Escherichia','Saccharomyces','Bacillus','Corynebacterium','Aspergillus','Yarrowia','Pseudomonas','Enterobacter')
SCIENTIFIC_NAMES = re.compile(r'(?<![A-Za-z])(?:'+'|'.join(r'(?:\s+|\\\s+|~)'.join(re.escape(word) for word in name.split()) for name in _SCIENTIFIC_NAMES)+r')(?![A-Za-z])')
OPAQUE_ARGS = {'cite', 'citep', 'citet', 'parencite', 'textcite', 'autocite',
               'citealp', 'citealt', 'citeauthor', 'citeyear', 'citeyearpar', 'citenum',
               'Citep', 'Citet', 'Citealp', 'Citealt', 'Citeauthor',
               'footcite', 'nocite', 'ref', 'eqref', 'autoref', 'cref', 'Cref',
               'label', 'includegraphics', 'bibliography', 'bibliographystyle',
               'url', 'path', 'input', 'include', 'hspace', 'vspace', 'cline',
               'cmidrule', 'color', 'textcolor', 'href', 'hypertarget', 'hyperlink', 'texttt', 'begin', 'end', 'ensuremath'}


def group_end(text, start, left='{', right='}'):
    depth = 0
    for i in range(start, len(text)):
        # An odd run of backslashes escapes a delimiter.
        slashes = len(text[:i]) - len(text[:i].rstrip('\\'))
        if slashes % 2:
            continue
        if text[i] == left:
            depth += 1
        elif text[i] == right:
            depth -= 1
            if depth == 0:
                return i + 1
    raise TranslationError('Unclosed TeX group; repair source before translating')


def mask_tex(text):
    """Mask commands, arguments that are identifiers, math, comments and numbers."""
    if TOKEN.search(text):
        raise TranslationError('Reserved translation token already present in source')
    saved = []
    def protect(value):
        token = f'RFPROTECT{len(saved):06d}TOKEN'
        saved.append(value)
        return token
    out = []
    i = 0
    depth = 0
    def next_nonspace(pos):
        while pos < len(text):
            if text[pos].isspace(): pos += 1
            elif text[pos] == '%':
                end = text.find('\n', pos)
                pos = len(text) if end < 0 else end + 1
            else: break
        return pos
    while i < len(text):
        opaque = OPAQUE.match(text, i)
        if opaque:
            out.append(protect(opaque.group())); i = opaque.end(); continue
        if text[i] == '%':
            end = text.find('\n', i)
            end = len(text) if end < 0 else end
            out.append(protect(text[i:end])); i = end; continue
        command = COMMAND.match(text, i)
        if command:
            name = command.group(1).rstrip('*')
            end = command.end()
            # Preserve optional command arguments and identifier arguments exactly.
            pos = next_nonspace(end)
            while pos < len(text) and text[pos] == '[':
                end = group_end(text, pos, '[', ']'); pos = next_nonspace(end)
            arg_count = 2 if name in ('multicolumn', 'multirow') else 1 if name in OPAQUE_ARGS else 0
            for _ in range(arg_count):
                pos = next_nonspace(end)
                if pos < len(text) and text[pos] == '{': end = group_end(text, pos)
            if name == 'begin':
                env = re.search(r'\{([^{}]+)\}$',text[i:end])
                pos = next_nonspace(end)
                if pos < len(text) and text[pos] == '[':
                    end = group_end(text, pos, '[', ']')
                # Tabular column specification is not natural-language prose.
                if env and env.group(1) in ('tabular','tabular*','tabularx','array'):
                    pos = next_nonspace(end)
                    for _ in range(2 if env.group(1) in ('tabular*','tabularx') else 1):
                        if pos < len(text) and text[pos] == '{':
                            end = group_end(text, pos); pos = next_nonspace(end)
            out.append(protect(text[i:end])); i = end; continue
        if text[i] in '{}&~#$':
            if text[i] == '{': depth += 1
            elif text[i] == '}': depth -= 1
            if depth < 0: raise TranslationError('Unmatched closing TeX brace')
            out.append(protect(text[i])); i += 1; continue
        scientific_name=SCIENTIFIC_NAMES.match(text,i)
        if scientific_name:
            out.append(protect(scientific_name.group()));i=scientific_name.end();continue
        number = re.match(r'\d+(?:[.,]\d+)*', text[i:])
        if number:
            out.append(protect(number.group())); i += len(number.group()); continue
        out.append(text[i]); i += 1
    if depth: raise TranslationError('Unclosed TeX brace; repair source before translating')
    return ''.join(out), saved


MIXED_ABBREVIATIONS={'pH','pO','pCO','pKa','qPCR','qRT','mRNA','rRNA','tRNA','siRNA','miRNA','scFv','GPo','Mut','mL','min','tanh','ReLU'}
PROSE_HEADINGS={'ABSTRACT','INTRODUCTION','BACKGROUND','METHOD','METHODS','RESULT','RESULTS','DISCUSSION','CONCLUSION','CONCLUSIONS','MODEL','MODELS','DATA','STUDY','STUDIES','TRAINING','VALIDATION','PREDICTION'}
# Exact proper publication names, like scientific binomials, are identifiers.
# Never extend this to arbitrary capitalized text or unchanged English prose.
PUBLICATION_IDENTIFIERS=frozenset({'ACS Engineering Au'})


def abbreviation_only(text):
    words=re.findall(r'[A-Za-z]+',text)
    residue=re.sub(r'[A-Za-z]+|[\s,;/()\[\].:+-]','',text)
    return bool(words) and not residue and all(w in MIXED_ABBREVIATIONS or (w.isupper() and 2<=len(w)<=8 and w not in PROSE_HEADINGS) for w in words)


def identifier_fragment(source,candidate):
    # An unchanged literal binomial is a scientific identifier, not English
    # prose. Keep this exception exact so cache/token numbering does not change.
    if source.strip()==candidate.strip()=='Penicillium chrysogenum':return True
    if source.strip()==candidate.strip() and source.strip() in PUBLICATION_IDENTIFIERS:return True
    normalize=lambda value:re.sub(r'\s+','',value.translate(str.maketrans('；，：（）',';,:()'))).lower()
    roman=re.fullmatch(r'\s*[;,:]?\s*\(([ivxlcdm]+)\)\s*',source,re.I)
    if roman and roman.group(1).lower() in {'i','ii','iii','iv','v','vi','vii','viii','ix','x','xi','xii','xiii','xiv','xv','xvi','xvii','xviii','xix','xx'} and normalize(source)==normalize(candidate):return True
    # A leading article has no standalone Chinese equivalent before an immutable
    # strain identifier. Restrict this exception to unchanged identifiers.
    before=source.strip().strip('(),.;:，。；：（）')
    after=candidate.strip().strip('(),.;:，。；：（）')
    before=re.sub(r'^(?:The|the|A|a|An|an)\s+','',before)
    return before==after and (before=='Research Square v' or abbreviation_only(before))


def scientific_unit_fragment(text):
    """SI symbols and labelled mass units only; never ordinary English prose."""
    unit=r'(?:kg|mg|ug|µg|μg|g|mL|L|mmol|mol|min|h|s)'
    return bool(re.search(r'\b'+unit+r'\b',text)) and bool(re.fullmatch(r'(?:'+unit+r'|[XSPOCN]|[\s,;/():.+−-])+',text))


UNIT_SPAN=re.compile(r'(?<![A-Za-z])(?:kg|mg|ug|g|mL|L|mmol|mol|min|h|s|[XSPOCN])(?:[\s,;/():.+−-]+(?:kg|mg|ug|g|mL|L|mmol|mol|min|h|s|[XSPOCN])){2,}(?![A-Za-z])')


def validate_unit(source, candidate):
    if not isinstance(candidate, str) or not candidate.strip():
        return False, 'Empty translation'
    if '\ufffd' in candidate:return False, 'Replacement character in translation'
    ellipsis=r'\.{3,}|…+|⋯+'
    if len(re.findall(ellipsis,TOKEN.sub('',candidate)))>len(re.findall(ellipsis,TOKEN.sub('',source))):
        return False, 'Translation introduced an ellipsis or omission placeholder'
    if TOKEN.findall(source) != TOKEN.findall(candidate):
        return False, 'Protected tokens changed, reordered or omitted'
    prose = TOKEN.sub('', candidate)
    if re.search(r'[\\{}$&\d]|```', prose):
        return False, 'Translation introduced TeX syntax'
    original = TOKEN.sub('', source)
    pairs=list(zip(TOKEN.split(source),TOKEN.split(candidate)))
    unchanged_units=[]
    language_pairs=[]
    for before,after in pairs:
        is_unit=scientific_unit_fragment(before)
        if is_unit and re.sub(r'\s+','',before)!=re.sub(r'\s+','',after):
            return False, 'Scientific unit symbols changed'
        unchanged_units.append(is_unit)
        old_units=Counter(re.sub(r'\s+','',m.group()) for m in UNIT_SPAN.finditer(before) if scientific_unit_fragment(m.group()))
        new_units=Counter(re.sub(r'\s+','',m.group()) for m in UNIT_SPAN.finditer(after) if scientific_unit_fragment(m.group()))
        if old_units and old_units!=new_units:return False, 'Scientific unit symbols changed'
        def language_only(text):
            return UNIT_SPAN.sub(lambda m:' ' if re.sub(r'\s+','',m.group()) in old_units else m.group(),text)
        language_pairs.append((language_only(before),language_only(after)))
    if scientific_unit_fragment(original) and re.sub(r'\s+','',original)==re.sub(r'\s+','',prose):
        return True, ''
    if not TOKEN.search(source) and identifier_fragment(original,prose):
        return True, ''
    if re.search(r'[A-Za-z]{2,}', original) and not re.search(r'[\u3400-\u9fff]', prose) and not identifier_fragment(original,prose):
        return False, 'English text has no Chinese translation'
    language_prose=''.join(' ' if same else after for (_,after),same in zip(language_pairs,unchanged_units))
    if re.search(r'(?:\b[A-Za-z][A-Za-z-]*[ ,;:]*){12,}', language_prose):
        return False, 'Long untranslated English span'
    for (before, after),same_unit in zip(language_pairs,unchanged_units):
        if same_unit:continue
        words = re.findall(r'\b[A-Za-z]{2,}\b', before)
        if words and not re.search(r'[\u3400-\u9fff]', after) and not identifier_fragment(before,after):
            return False, 'Untranslated prose between protected tokens'
        old_words = re.findall(r'\b[A-Za-z]+\b', before.lower())
        new_words = re.findall(r'\b[A-Za-z]+\b', after.lower())
        original_case=re.findall(r'\b[A-Za-z]+\b',before)
        triples = {tuple(old_words[i:i+3]) for i in range(len(old_words)-2) if not all(w.isupper() or abbreviation_only(w) for w in original_case[i:i+3])}
        for title in PUBLICATION_IDENTIFIERS:
            # Only exact, source-present names; other copied prose still fails.
            pattern=r'(?<![A-Za-z])'+re.escape(title)+r'(?![A-Za-z])'
            if re.search(pattern,before) and re.search(pattern,after):
                words=re.findall(r'\b[A-Za-z]+\b',title.lower())
                triples.difference_update(tuple(words[i:i+3]) for i in range(len(words)-2))
        # Preserve cited author lists; copied surnames are not untranslated prose.
        name=r'(?:(?:von|van|de|del|da|dos)\s+)?[A-Z][A-Za-z-]+'
        for authors in re.finditer(r'\b'+name+r'(?:,\s*'+name+r')+,\s*and\s+'+name+r'\b',before):
            surnames=[m.group().lower() for m in re.finditer(name,authors.group())]
            if not surnames or not set(surnames)<=DOCUMENT_AUTHOR_NAMES.get():continue
            words=re.findall(r'\b[A-Za-z]+\b',authors.group().lower())
            triples.difference_update(tuple(words[i:i+3]) for i in range(len(words)-2))
        if any(tuple(new_words[i:i+3]) in triples for i in range(len(new_words)-2)):
            return False, 'Untranslated English phrase retained'
    if len(prose.strip()) < max(1, len(re.findall(r'\b[A-Za-z]+\b', original)) // 2):
        return False, 'Likely truncated translation'
    return True, ''


def prose_units(masked, limit=1800):
    # Bound requests without ever splitting a protected token or ordinary word.
    units, current = [], ''
    for part in re.findall(r'RFPROTECT\d{6}TOKEN|\s+|[^\s]+?(?=RFPROTECT\d{6}TOKEN|\s|$)', masked):
        if current and len(current) + len(part) > limit:
            units.append(current); current = ''
        current += part
        if '\n\n' in part:
            units.append(current); current = ''
    if current:
        units.append(current)
    return units


def translate_plain_slots(unit, ask, directory, context, entry, deadline):
    """Validate an opt-in complete unit, otherwise reinsert protected spans locally."""
    import os
    if os.environ.get('RF_TRANSLATION_BATCH_UNITS')=='1' and TOKEN.search(unit):
        if deadline is not None and time.time()>=deadline:raise TranslationError('Translation deadline reached')
        entry['attempts']+=1
        candidate=ask(unit,'Translate the complete unit, preserving every RFPROTECT token exactly and in order. Return Chinese prose only, with the tokens in place.')
        if isinstance(candidate,str):candidate=re.sub(r'\bet\s+al\.', '\u7b49', candidate)
        if validate_unit(unit,candidate)[0]:return candidate
        # Malformed batch output cannot pass: retain the established slot path.
    slots=directory/'plain_slots';slots.mkdir(exist_ok=True)
    if os.environ.get('RF_TRANSLATION_BATCH_UNITS')=='1':
        pending=[]
        for part in re.split('('+TOKEN.pattern+')',unit):
            if not part or TOKEN.fullmatch(part) or not re.search(r'[A-Za-z]{2}',part) or identifier_fragment(part,part):continue
            digest=hashlib.sha256(('plain-slots-v1'+context+'\0'+part).encode()).hexdigest()
            cache=translation_cache_path(slots,digest)
            if cache.exists() and validate_unit(part,json.loads(cache.read_text(encoding='utf-8')).get('text'))[0]:continue
            pending.append({'id':str(len(pending)),'text':part.strip(),'source':part,'digest':digest,'cache':cache})
        if len(pending)>1:
            if deadline is not None and time.time()>=deadline:raise TranslationError('Translation deadline reached')
            entry['attempts']+=1
            raw=ask(json.dumps({'slots':[{'id':r['id'],'text':r['text']} for r in pending]},ensure_ascii=False),
                    'RF_SLOT_BATCH_V1: Translate each slot independently. IDs are identifiers, not prose. Return all IDs exactly once.')
            try:
                from reviewforge import extract_json
                values=extract_json(raw)['translations']
                if not isinstance(values,list) or len(values)!=len(pending) or {r['id'] for r in values}!={r['id'] for r in pending}:raise ValueError('Incomplete slot batch')
                translated={r['id']:r['text'] for r in values}
                for row in pending:
                    value=translated[row['id']]
                    if isinstance(value,str):value=re.sub(r'\bet\s+al\.', '\u7b49', value)
                    if not validate_unit(row['source'],value)[0]:continue
                    value=re.match(r'\s*',row['source']).group()+value.strip()+re.search(r'\s*$',row['source']).group()
                    atomic_json(row['cache'],{'source_sha256':row['digest'],'text':value})
            except (ValueError,KeyError,TypeError):pass # Exact individual validation/retry below remains authoritative.
    result=[]
    for part in re.split('('+TOKEN.pattern+')',unit):
        if not part or TOKEN.fullmatch(part) or not re.search(r'[A-Za-z]{2}',part):
            result.append(part);continue
        if identifier_fragment(part,part):
            result.append(part);continue
        digest=hashlib.sha256(('plain-slots-v1'+context+'\0'+part).encode()).hexdigest()
        cache=translation_cache_path(slots,digest);translated=None
        if cache.exists():
            record=json.loads(cache.read_text(encoding='utf-8'))
            if record.get('source_sha256')==digest and validate_unit(part,record.get('text'))[0]:translated=record['text']
        reason='Translate this prose fragment only. All adjacent formulas, citations and markup are inserted by code; do not reconstruct them.'
        for attempt in range(2):
            if translated is not None:break
            if deadline is not None and time.time()>=deadline:raise TranslationError('Translation deadline reached')
            entry['attempts']+=1
            value=ask(part.strip(),reason)
            if isinstance(value,str):value=re.sub(r'\bet\s+al\.', '\u7b49', value)
            ok,why=validate_unit(part,value)
            if ok:
                translated=re.match(r'\s*',part).group()+value.strip()+re.search(r'\s*$',part).group()
                atomic_json(cache,{'source_sha256':digest,'text':translated})
            else:
                reason=why
                entry['failed_fragment']=part
                entry['rejected_text']=value
        if translated is None:raise TranslationError(reason)
        result.append(translated)
    candidate=''.join(result)
    ok,why=validate_unit(unit,candidate)
    if not ok:raise TranslationError(why)
    return candidate


def translate_fragment(text, ask, directory, context, reports, deadline=None):
    masked, saved = mask_tex(text)
    output = []
    failed = []
    for unit in prose_units(masked):
        if not re.search(r'[A-Za-z]{2}', TOKEN.sub('', unit)):
            output.append(unit); continue
        digest = hashlib.sha256((context + '\0' + unit).encode()).hexdigest()
        path = translation_cache_path(directory,digest)
        entry = {'id': digest, 'status': 'FAILED', 'attempts': 0}
        candidate = None
        if path.exists():
            try:
                cached = json.loads(path.read_text(encoding='utf-8'))
                if cached.get('source_sha256') == digest and validate_unit(unit, cached.get('text'))[0]:
                    candidate = cached['text']; entry['cached'] = True
            except (ValueError, OSError, TypeError):
                pass
        if candidate is None:
            try:
                candidate = translate_plain_slots(unit, ask, directory, context, entry, deadline)
            except Exception as exc:
                entry['reason'] = str(exc) if isinstance(exc, TranslationError) else type(exc).__name__ + ': translation request failed'
        if candidate is not None:
            # Preserve boundaries between commands/paragraphs even if the model strips whitespace.
            candidate = re.match(r'\s*', unit).group() + candidate.strip() + re.search(r'\s*$', unit).group()
            atomic_json(path, {'source_sha256': digest, 'text': candidate})
            entry['status'] = 'PASS'
            output.append(candidate)
        reports.append(entry)
        atomic_json(directory.parent/'translation_progress.json', reports)
        if candidate is None:
            failed.append((digest,entry.get('reason','incomplete')))
    if failed:
        raise TranslationError('Translation units failed: '+str(len(failed))+'; first '+failed[0][0][:12]+'; '+failed[0][1])
    result = ''.join(output)
    return TOKEN.sub(lambda m: saved[int(m.group()[9:15])], result)


def translate_document(tex, workspace, ask, context='', deadline=None):
    ws = Path(workspace)
    directory = ws/'reports'/'translation_units'
    directory.mkdir(parents=True, exist_ok=True)
    reports = []
    report = {'status': 'FAILED', 'source_sha256': hashlib.sha256(tex.encode()).hexdigest(),
              'units': reports, 'limitations': ['Text inside protected TikZ/math/verbatim and external figures is preserved; inspect visually.']}
    author_token=DOCUMENT_AUTHOR_NAMES.set(document_author_names(tex))
    try:
        start = tex.find(r'\begin{document}')
        end = tex.rfind(r'\end{document}')
        if start < 0 or end < start: raise TranslationError('Complete TeX document required')
        visible_body = re.sub(r'(?m)(?<!\\)%.*$', '', tex[start:end])
        if re.search(r'\\(?:input|include)\b', visible_body):
            raise TranslationError('Flatten external input/include manuscript sections before translation')
        preamble = tex[:start]
        title = re.search(r'\\title(?:\[[^]]*\])?\{', preamble)
        if title:
            stop = group_end(preamble, title.end()-1)
            original = preamble[title.end():stop-1]
            value = translate_fragment(original, ask, directory, context, reports, deadline)
            preamble = preamble[:title.end()] + value + preamble[stop-1:]
        if not re.search(r'\\(?:usepackage(?:\[[^]]*\])?\{[^}]*ctex|documentclass(?:\[[^]]*\])?\{ctex)', preamble):
            preamble += '\\usepackage[UTF8]{ctex}\n'
        body = translate_fragment(tex[start:end], ask, directory, context, reports, deadline)
        result = preamble + body + tex[end:]
        from manuscript_integrity import CITES, LABEL, REF
        for pattern in (re.compile(CITES.pattern,re.I),LABEL,REF):
            if Counter(m.group() for m in pattern.finditer(tex)) != Counter(m.group() for m in pattern.finditer(result)):
                raise TranslationError('Protected citation, label or cross-reference changed')
        if [m.group() for m in OPAQUE.finditer(tex)] != [m.group() for m in OPAQUE.finditer(result)]:
            raise TranslationError('Protected math or scientific environment changed')
        report.update(status='PASS', output_sha256=hashlib.sha256(result.encode()).hexdigest(), completed_units=len(reports))
        return result
    finally:
        try:atomic_json(ws/'reports'/'translation_gate.json', report)
        finally:DOCUMENT_AUTHOR_NAMES.reset(author_token)

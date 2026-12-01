"""Opt-in source-bound figure export views and scoped coherence checks.

Pure rendering never approves science or changes native accepted candidates.
Only manifest-enumerated floats and the explicit export geometry may change.
"""
from pathlib import Path
import copy, hashlib, json, re, shutil

FLOAT = re.compile(r'\\begin\{(?P<env>figure\*?)\}(?:\[[^]]*\])?[\s\S]*?\\end\{(?P=env)\}')
GEOMETRY = re.compile(r'(?m)^\\usepackage\[[^\r\n]*\]\{geometry\}[^\r\n]*')
HEX = re.compile(r'[0-9a-f]{64}')
IDENT = re.compile(r'[A-Za-z0-9_.:-]{1,100}')
SUFFIX = ''' In this same coherence response, independently assess the supplied
figure_delta, not the superseded figure captions in manuscript source. Review
only the two declared new figures/caption pairs against their exact quoted sources,
data, scientific descriptions and declared measurement/fit/validation boundaries.
The current coherence batch can be a PARTIAL manuscript window. The supplied
placements are computed from ALL complete adapted manuscript packets, and give
each figure's actual owning unit, exact full environment and literal reference
passages. manuscript_coverage distinguishes full inventory from this partial
batch. A figure absent from the current batch is not absent from the manuscript.
Assess integration against placements, never infer global absence from a partial
window. Both captions are explicitly supplied even when their owning unit is
outside this batch. Do not require every figure to occur in every subsection.
Do not re-review unchanged prose merely because a figure changed. Return also
figure_checks:[{figure_id:str,caption_ids:[str],source_ids:[str],claim_ids:[str],
status:"pass"|"fail",explanation:str,issues:[str]}]. Include exactly every supplied
figure and both caption IDs, all its claim IDs and all its source IDs. A negative
check is valid and blocks export; do not invent approval or unseen inspection.
The PDF/SVG hashes bind the inspected drawing descriptions, not proof that you
visually inspected rendered graphics. Final visual verification remains separate.'''

def digest(value):
    return hashlib.sha256(value if isinstance(value, bytes) else value.encode('utf-8')).hexdigest()

def _json(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))

def _path(run, value):
    if not isinstance(value, str):raise ValueError('Missing figure evidence/asset path')
    root=Path(run).resolve();target=(root/value).resolve()
    if not target.is_relative_to(root) or not target.is_file():raise ValueError('Figure path is missing or outside run')
    return target

def _checked_file(run, row):
    path=_path(run,row.get('path'))
    if not isinstance(row.get('sha256'),str) or not HEX.fullmatch(row['sha256']) or digest(path.read_bytes())!=row['sha256']:
        raise ValueError('Figure file SHA binding changed')
    return path

def _caption(text):
    if not isinstance(text,str) or not text.strip() or len(text)>3000:raise ValueError('Incomplete figure caption')
    if re.search(r'\\(?:input|include|includegraphics|write\d*|openout|read|catcode|def|newcommand|begin|end)\b',text):
        raise ValueError('Caption contains an out-of-scope command')
    return text

def _figures(tex):
    result={}
    for m in FLOAT.finditer(tex):
        labels=re.findall(r'\\label\{([^{}]+)\}',m.group())
        if len(labels)!=1 or labels[0] in result:raise ValueError('Figure label inventory is ambiguous')
        result[labels[0]]=m
    return result

def body_view(tex):
    return GEOMETRY.sub('<EXPORT_GEOMETRY>',FLOAT.sub('',tex))

def citekeys(tex):
    return {key.strip() for group in re.findall(r'\\cite\w*\*?(?:\[[^]]*\])*\{([^}]+)\}',tex) for key in group.split(',')}

def load_manifest(run, manifest=None):
    if manifest is None:
        path=Path(run)/'figure_adaptation.json'
        if not path.exists():return None
        manifest=_json(path)
    elif not isinstance(manifest,dict):manifest=_json(manifest)
    spec=copy.deepcopy(manifest)
    if spec.get('schema')!=1 or not spec.get('replacements') or not isinstance(spec.get('retire',[]),list):
        raise ValueError('Invalid figure adaptation manifest')
    if digest((Path(run)/'review_en.tex').read_bytes())!=spec.get('master_source_sha256'):
        raise ValueError('Figure manifest belongs to another master source')
    ids=set();labels=set();source_ids=set();filenames=set()
    for source in spec.get('sources',[]):
        if not IDENT.fullmatch(source.get('id','')) or source['id'] in source_ids:raise ValueError('Ambiguous figure source ID')
        source_ids.add(source['id']);path=_checked_file(run,source)
        quote=source.get('quote')
        if not isinstance(quote,str) or not quote.strip() or len(quote)>5000 or quote not in path.read_text(encoding='utf-8'):
            raise ValueError('Figure source quotation is not exact')
        if source.get('quote_sha256')!=digest(quote) or not source.get('locator') or not source.get('citekey'):
            raise ValueError('Figure quotation identity or location missing')
    for figure in spec['replacements']:
        if not IDENT.fullmatch(figure.get('id','')) or figure['id'] in ids:raise ValueError('Ambiguous figure ID')
        ids.add(figure['id']);label=figure.get('label')
        if not isinstance(label,str) or not label.startswith('fig:') or label in labels:raise ValueError('Ambiguous figure target')
        labels.add(label)
        if not figure.get('old_environment_sha256') or any(not HEX.fullmatch(x) for x in figure['old_environment_sha256']):raise ValueError('Original figure binding required')
        if not figure.get('source_ids') or set(figure['source_ids'])-source_ids:raise ValueError('Figure lacks bound sources')
        claims=figure.get('claims',[])
        if not claims or len({c.get('id') for c in claims})!=len(claims):raise ValueError('Figure claims need unique IDs')
        for claim in claims:
            if not IDENT.fullmatch(claim.get('id','')) or not claim.get('description') or not claim.get('source_ids') or set(claim['source_ids'])-set(figure['source_ids']):raise ValueError('Figure claim is not source-bound')
        for language in ('en','zh'):
            caption=_caption(figure.get('captions',{}).get(language))
            if figure.get('caption_sha256',{}).get(language)!=digest(caption):raise ValueError('Figure caption SHA changed')
            asset=figure.get('assets',{}).get(language,{})
            path=_checked_file(run,asset)
            if path.suffix.lower()!='.pdf':raise ValueError('A publication PDF asset is required')
            import fitz
            with fitz.open(path) as document:
                if len(document)!=1:raise ValueError('Figure asset must be one page')
                width,height=document[0].rect.width*25.4/72,document[0].rect.height*25.4/72
            if abs(width-183)>.15 or abs(width-asset.get('width_mm',0))>.15 or abs(height-asset.get('height_mm',0))>.15:raise ValueError('Figure dimensions changed; no implicit shrinking')
            if not re.fullmatch(r'[A-Za-z0-9_.-]+\.pdf',asset.get('export_filename','')):raise ValueError('Unsafe figure export filename')
            if asset['export_filename'] in filenames:raise ValueError('Figure asset export filename collision')
            filenames.add(asset['export_filename'])
    for retired in spec.get('retire',[]):
        if retired.get('label') in labels or not retired.get('old_environment_sha256') or any(not HEX.fullmatch(h) for h in retired['old_environment_sha256']):raise ValueError('Retired figure must be independently bound')
        labels.add(retired['label'])
    return spec

def manifest_digest(spec):
    return digest(json.dumps(spec,sort_keys=True,ensure_ascii=False,separators=(',',':')))

def figure_environment(figure,language='en'):
    return '\n'.join([r'\begin{figure*}[!tp]','% RF_FULL_WIDTH_FIGURE',r'\centering',
        r'\includegraphics[width=\textwidth]{figures/'+figure['assets'][language]['export_filename']+'}',
        r'\caption{'+figure['captions'][language]+r'}\label{'+figure['label']+'}',r'\end{figure*}'])

def checked_figure_environment(environment,figure,language='en'):
    """Only exact reviewed content, optionally with our exact layout anchors."""
    canonical=figure_environment(figure,language)
    if environment==canonical:return True
    anchor=re.search(r'\\hypertarget\{rf-wide-(\d+)-start\}\{\}',environment)
    if not anchor:return False
    from publication_export import mark_wide_material
    marked=mark_wide_material(canonical)
    for edge in ('start','end'):
        marked=marked.replace('rf-wide-0000-'+edge,'rf-wide-'+anchor.group(1)+'-'+edge)
    return environment==marked


def _replace(tex,spec,language,require_inventory):
    found=_figures(tex);configured={x['label']:x for x in spec['replacements']};retired={x['label']:x for x in spec.get('retire',[])}
    if set(found)-set(configured)-set(retired):raise ValueError('Unconfigured figure cannot be adapted')
    if require_inventory and set(configured)-set(found):raise ValueError('Required new figure is missing')
    revised=tex
    for label,match in sorted(found.items(),key=lambda item:item[1].start(),reverse=True):
        old=match.group();row=configured.get(label) or retired[label]
        canonical=figure_environment(row,language) if label in configured else ''
        if label in configured and checked_figure_environment(old,row,language):continue
        # Idempotence is confined to exact canonical approved captions/assets.
        if old!=canonical and digest(old) not in row['old_environment_sha256']:
            raise ValueError('Original figure environment SHA changed')
        if label in retired and re.search(r'\\(?:ref|autoref|cref|Cref)\{'+re.escape(label)+r'\}',FLOAT.sub('',tex)):
            raise ValueError('Retired figure still has a prose reference')
        revised=revised[:match.start()]+canonical+revised[match.end():]
    return revised

def render_figure_view(tex,run,manifest=None,language='en'):
    spec=load_manifest(run,manifest)
    if spec is None:return tex,{'status':'NOT_CONFIGURED'}
    if language not in ('en','zh'):raise ValueError('Unknown figure language')
    revised=_replace(tex,spec,language,True)
    if len(GEOMETRY.findall(revised))!=1:raise ValueError('Export needs one explicit geometry declaration')
    revised=GEOMETRY.sub(lambda _:r'\usepackage[top=18mm,bottom=18mm,left=13.5mm,right=13.5mm,columnsep=6mm]{geometry}',revised,count=1)
    if body_view(revised)!=body_view(tex):raise ValueError('Nonfigure prose or mathematics changed')
    if citekeys(revised)!=citekeys(tex):raise ValueError('Figure adaptation removed or added manuscript citation coverage')
    refs=set(re.findall(r'\\(?:ref|autoref|cref|Cref)\{(fig:[^{}]+)\}',revised))
    if refs-set(_figures(revised)):raise ValueError('Figure adaptation created a dangling reference')
    return revised,{'status':'SOURCE_BOUND_EXPORT_VIEW','manifest_sha256':manifest_digest(spec),
        'input_sha256':digest(tex),'view_sha256':digest(revised),'nonfigure_body_sha256':digest(body_view(tex)),
        'nonfigure_bytes_identical':True,'language':language,'scientific_approval':False,
        'figure_ids':[f['id'] for f in spec['replacements']]}

def adapt_coherence_packets(packets,run,manifest=None):
    spec=load_manifest(run,manifest)
    if spec is None:return packets
    all_before=''.join(row['text'] for row in packets)
    adapted=[]
    for row in packets:
        text=_replace(row['text'],spec,'en',False)
        if FLOAT.sub('',text)!=FLOAT.sub('',row['text']):raise ValueError('Coherence figure view changed accepted prose')
        adapted.append({**row,'text':text})
    if citekeys(''.join(row['text'] for row in adapted))!=citekeys(all_before):raise ValueError('Coherence figure view lost citation coverage')
    if set(_figures(''.join(row['text'] for row in adapted)))!={f['label'] for f in spec['replacements']}:raise ValueError('Coherence figure inventory incomplete')
    return adapted

def figure_review_bundle(run,manifest=None):
    spec=load_manifest(run,manifest)
    if spec is None:return None
    return {'manifest_sha256':manifest_digest(spec),'scope':'Only new figure/caption material; unchanged accepted prose is reused. No additional model round.',
        'figures':[{'figure_id':f['id'],'caption_ids':[f['id']+':en',f['id']+':zh'],'captions':f['captions'],
            'source_ids':f['source_ids'],'claims':f['claims'],'scientific_description':f['scientific_description'],
            'data':f.get('data',[]),'assets':{k:{a:v for a,v in r.items() if a!='path'} for k,r in f['assets'].items()}} for f in spec['replacements']],
        'sources':[{k:v for k,v in s.items() if k!='path'} for s in spec['sources']],
        'visual_scope':'Text-based source/claim check only. Actual rendered graphics require separate bound visual verification.'}

def figure_placements(packets,spec):
    """Bind global integration to complete exact adapted packets, not windows."""
    if not isinstance(packets,list) or not packets:
        raise ValueError('Figure integration needs complete adapted packets')
    if any(not isinstance(p.get('unit_id'),str) or not isinstance(p.get('text'),str) for p in packets):
        raise ValueError('Figure placement packet identity missing')
    if len({p['unit_id'] for p in packets})!=len(packets):
        raise ValueError('Complete figure placement packets must have unique unit IDs')
    configured={f['label']:f for f in spec['replacements']};placements={}
    for packet in packets:
        for label,match in _figures(packet['text']).items():
            if label not in configured or label in placements:raise ValueError('Full figure placement inventory is ambiguous')
            if not checked_figure_environment(match.group(),configured[label],'en'):
                raise ValueError('Full figure placement is not the canonical adapted environment')
            placements[label]={'figure_id':configured[label]['id'],'label':label,'unit_id':packet['unit_id'],
                'figure_environment':match.group(),'figure_environment_sha256':digest(match.group()),
                'reference_passages':[]}
    if set(placements)!=set(configured):raise ValueError('Full figure placement inventory is incomplete')
    for packet in packets:
        text=packet['text'];floats=list(FLOAT.finditer(text))
        for label,placement in placements.items():
            for match in re.finditer(r'\\(?:ref|autoref|cref|Cref)\{'+re.escape(label)+r'\}',text):
                if any(m.start()<=match.start()<m.end() for m in floats):continue
                previous=text.rfind('\n\n',0,match.start())
                start=max(previous+2 if previous>=0 else 0,match.start()-600,0)
                stop=text.find('\n\n',match.end());stop=len(text) if stop<0 else stop
                stop=min(stop,match.end()+600)
                passage=text[start:stop]
                placement['reference_passages'].append({'unit_id':packet['unit_id'],'passage':passage,
                    'passage_sha256':digest(passage),'start':start,'end':stop})
    return [placements[f['label']] for f in spec['replacements']]

def augment_coherence_batch(batch,run,manifest=None,number=1,packets=None):
    if number!=1:return batch,''
    bundle=figure_review_bundle(run,manifest)
    if bundle is None:return batch,''
    spec=load_manifest(run,manifest)
    placements=figure_placements(packets,spec)
    complete_ids=[p['unit_id'] for p in packets]
    current=batch.get('units',[])
    current_ids=sorted({p['unit_id'] for p in current})
    current_labels=sorted({label for p in current for label in _figures(p['text'])})
    coverage={'complete_packet_set_sha256':digest(json.dumps(packets,sort_keys=True)),
        'full_manuscript_unit_ids':complete_ids,'full_manuscript_figure_labels':sorted(p['label'] for p in placements),
        'current_batch_unit_ids':current_ids,'current_batch_complete_figure_labels':current_labels,
        'current_batch_is_partial_inventory':set(current_ids)!=set(complete_ids) or any(
            p.get('window_start',0)!=0 or p.get('window_end',len(p['text']))!=p.get('unit_length',len(p['text'])) for p in current)}
    bundle={**bundle,'placements':placements,'manuscript_coverage':coverage}
    return {**batch,'figure_delta':bundle},SUFFIX

def validate_figure_checks(verdict,bundle):
    if bundle is None:return True
    rows=verdict.get('figure_checks')
    if not isinstance(rows,list) or len(rows)!=len(bundle['figures']):raise ValueError('Every new figure needs exactly one scoped check')
    expected={f['figure_id']:f for f in bundle['figures']};seen=set()
    for row in rows:
        if not isinstance(row,dict) or row.get('figure_id') not in expected or row['figure_id'] in seen:raise ValueError('Unknown or duplicate figure check')
        seen.add(row['figure_id']);f=expected[row['figure_id']]
        for field,wanted in [('caption_ids',f['caption_ids']),('source_ids',f['source_ids']),('claim_ids',[c['id'] for c in f['claims']])]:
            values=row.get(field)
            if not isinstance(values,list) or any(not isinstance(x,str) for x in values) or len(values)!=len(set(values)) or set(values)!=set(wanted):raise ValueError('Figure review ID coverage is incomplete')
        if row.get('status') not in ('pass','fail') or not isinstance(row.get('explanation'),str) or not row['explanation'].strip() or not isinstance(row.get('issues'),list) or any(not isinstance(x,str) or not x.strip() for x in row['issues']):raise ValueError('Invalid scoped figure review result')
        if row['status']=='pass' and row['issues']:raise ValueError('A passing figure check cannot retain unresolved issues')
    return True

def record_figure_review(run,verdict,bundle,coherence_input_sha256):
    validate_figure_checks(verdict,bundle)
    if not isinstance(coherence_input_sha256,str) or not HEX.fullmatch(coherence_input_sha256):raise ValueError('Coherence input SHA required')
    cache=Path(run)/'reports/coherence_cache'/(coherence_input_sha256+'.json')
    saved=_json(cache)
    if saved.get('input_sha256')!=coherence_input_sha256 or saved.get('verdict',{}).get('figure_checks')!=verdict['figure_checks']:
        raise ValueError('Scoped figure check is not the bound cached coherence response')
    previous_path=Path(run)/'reports/figure_adaptation_review.json'
    if previous_path.exists():
        previous_bytes=previous_path.read_bytes()
        historical=Path(run)/'reports/figure_review_history'/(digest(previous_bytes)+'.json')
        historical.parent.mkdir(exist_ok=True)
        if historical.exists() and historical.read_bytes()!=previous_bytes:raise ValueError('Historical figure review archive changed')
        if not historical.exists():historical.write_bytes(previous_bytes)
    record={'manifest_sha256':bundle['manifest_sha256'],'coherence_input_sha256':coherence_input_sha256,
        'coherence_cache_sha256':digest(cache.read_bytes()),
        'figure_checks':verdict['figure_checks'],'status':'MODEL_FIGURE_PASS' if all(r['status']=='pass' for r in verdict['figure_checks']) else 'BLOCKED_FIGURE_REVISION',
        'expert_verified':False,'scope':'Figure delta only; separate coherence findings determine the affected unit state'}
    from reviewforge import atomic_json
    atomic_json(Path(run)/'reports/figure_adaptation_review.json',record)
    return record

def require_figure_review(run,manifest=None):
    bundle=figure_review_bundle(run,manifest)
    if bundle is None:return {'status':'NOT_CONFIGURED'}
    record=_json(Path(run)/'reports/figure_adaptation_review.json')
    if record.get('manifest_sha256')!=bundle['manifest_sha256'] or record.get('status')!='MODEL_FIGURE_PASS':raise ValueError('New figure delta is not source-bound independently reviewed')
    validate_figure_checks(record,bundle)
    key=record.get('coherence_input_sha256','')
    if not isinstance(key,str) or not HEX.fullmatch(key):raise ValueError('Missing bound coherence input')
    cache=Path(run)/'reports/coherence_cache'/(key+'.json')
    saved=_json(cache)
    if digest(cache.read_bytes())!=record.get('coherence_cache_sha256') or saved.get('input_sha256')!=key or saved.get('verdict',{}).get('figure_checks')!=record['figure_checks']:
        raise ValueError('Scoped figure response changed or is not bound to its coherence cache')
    if any(r['status']!='pass' for r in record['figure_checks']):raise ValueError('New figure scientific issue remains unresolved')
    return record

def install_assets(output,run,manifest=None):
    spec=load_manifest(run,manifest)
    if spec is None:return
    require_figure_review(run,spec)
    target=Path(output)/'figures';target.mkdir(parents=True,exist_ok=True)
    if not target.resolve().is_relative_to(Path(output).resolve()):raise ValueError('Export figure directory escaped output')
    for figure in spec['replacements']:
        for asset in figure['assets'].values():
            source=_checked_file(run,asset);shutil.copyfile(source,target/asset['export_filename'])

def adapted_compaction_report(tex,run,manifest=None):
    spec=load_manifest(run,manifest)
    if spec is None:return None
    require_figure_review(run,spec);found=_figures(tex)
    if set(found)!={f['label'] for f in spec['replacements']}:raise ValueError('Adapted figure inventory changed before compaction')
    for f in spec['replacements']:
        if not any(checked_figure_environment(found[f['label']].group(),f,language) for language in ('en','zh')):
            raise ValueError('Adapted caption or graphical source changed')
    return {'status':'PASS','policy':'Preserve exactly source-bound independently checked author figure assets; no generic redrawing',
            'preserved_source_bound_figures':len(found),'removed_redundant':0,'model_calls':0,'manifest_sha256':manifest_digest(spec)}

def localize_checked_figures(chinese,run,manifest=None):
    """Install already jointly reviewed caption/asset pairs; never approve prose.

    Native translation receipts remain unchanged. This separate receipt covers
    ONLY the deterministic figure delta; delivery must verify both scopes.
    """
    spec=load_manifest(run,manifest)
    if spec is None:return chinese,{'status':'NOT_CONFIGURED'}
    require_figure_review(run,spec)
    found=_figures(chinese)
    if set(found)!={f['label'] for f in spec['replacements']}:raise ValueError('Chinese figure inventory changed')
    revised=chinese
    for figure in sorted(spec['replacements'],key=lambda f:found[f['label']].start(),reverse=True):
        match=found[figure['label']]
        graphics=re.findall(r'\\includegraphics(?:\[[^]]*\])?\{([^{}]+)\}',match.group())
        allowed={'figures/'+figure['assets'][language]['export_filename'] for language in ('en','zh')}
        if len(graphics)!=1 or graphics[0] not in allowed:raise ValueError('Chinese graphical source differs from the paired checked asset')
        revised=revised[:match.start()]+figure_environment(figure,'zh')+revised[match.end():]
    if body_view(revised)!=body_view(chinese):raise ValueError('Figure localization changed Chinese prose or mathematics')
    if citekeys(revised)!=citekeys(chinese):raise ValueError('Figure localization changed citation coverage')
    return revised,{'status':'CHECKED_PAIRED_FIGURE_LOCALIZATION','manifest_sha256':manifest_digest(spec),
        'input_sha256':digest(chinese),'output_sha256':digest(revised),'nonfigure_body_sha256':digest(body_view(chinese)),
        'nonfigure_bytes_identical':True,'native_translation_receipts_modified':False,
        'scope':'Only jointly coherence-reviewed bilingual captions and exact paired graphical assets; unchanged Chinese prose retains its native translation review scope.'}

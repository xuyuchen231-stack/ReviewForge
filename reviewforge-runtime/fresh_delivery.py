"""Complete native-science to bounded translation/export, without a fake parent."""
import hashlib
import json
import datetime
from pathlib import Path

from reviewforge import atomic_json
from fresh_admission import read,sha,validate_scope


def validate_science(run,state,report):
    from autonomous_review import current_accepted_candidate
    from synthesis_pipeline import units,digest
    from figure_adaptation import adapt_coherence_packets
    run=Path(run);original=(run/'review_en.tex').read_text(encoding='utf-8')
    allunits=units(original);expected={u['id'] for u in allunits}
    if (not expected or set(report.get('accepted_ids',[]))!=expected
        or any(t.get('status')!='completed' for t in state['tasks'].values())
        or report.get('retained_original_units') or report.get('bibliography_unresolved')):
        raise ValueError('Fresh scientific manuscript incomplete; no translation or final export admitted')
    packets=[];candidate=original;accepted_bodies={}
    for unit in allunits:
        body=current_accepted_candidate(run,unit,original)
        if body is None:raise ValueError('Fresh scientific acceptance is stale: '+unit['id'])
        accepted_bodies[unit['id']]=body
        packets.append({'unit_id':unit['id'],'heading':unit['heading'],'text':body,'review_status':'model_review_passed'})
    packets=adapt_coherence_packets(packets,run)
    snapshot=digest(json.dumps(packets,sort_keys=True))
    rounds=state.get('coherence_rounds',0)
    path=run/'reports'/('coherence_%02d.json'%rounds)
    if not path.is_file():raise ValueError('Fresh complete manuscript has no independent coherence result')
    coherence=read(path)
    if (state.get('coherence_error') or coherence.get('status')!='complete'
        or coherence.get('completed_batches')!=coherence.get('total_batches')
        or coherence.get('manuscript_snapshot_sha256')!=snapshot or coherence.get('requeued')
        or any(i.get('severity')=='major' for i in coherence.get('verdict',{}).get('issues',[]))):
        raise ValueError('Fresh manuscript coherence is incomplete, negative or stale')
    english=run/'output/review_en.tex'
    if not english.is_file():raise ValueError('Fresh accepted assembly is missing')
    for unit in reversed(allunits):
        candidate=candidate[:unit['start']]+accepted_bodies[unit['id']]+candidate[unit['end']:]
    from bibliography_delivery import prepare_inline_bibliography
    literature=read(run/'literature.json')
    candidate,_,unresolved=prepare_inline_bibliography(candidate,{row.get('key'):row for row in literature if isinstance(row,dict)})
    if unresolved or english.read_text(encoding='utf-8')!=candidate:
        raise ValueError('Fresh output assembly differs from the exact actual accepted scientific units')
    if (run/'figure_adaptation.json').is_file():
        from figure_adaptation import require_figure_review
        require_figure_review(run)
    return {'source_sha256':sha(english),'accepted_ids':sorted(expected),
            'coherence_file':str(path.relative_to(run)),'coherence_sha256':sha(path),
            'expert_verified':False,'scientific_status':'ALL_NATIVE_MODEL_GATES_PASSED'}


def deliver(run,state,report,chat,translate=True):
    """Called under the original lock; final delivery needs actual image QA."""
    from manuscript_requirements import audit
    from translation_workflow import translate_tex,document_units
    from translation_receipts import load as load_receipts
    from evidence_transport import encode_context_payload
    from portable_export import copy_dependencies,package_bilingual
    import shutil
    run=Path(run);path=run/'autonomous_state.json';scope=validate_scope(state,path)
    science=validate_science(run,state,report)
    directory=run/'fresh_delivery';directory.mkdir(exist_ok=True)
    english=(run/'output/review_en.tex').read_text(encoding='utf-8')
    literature=read(run/'literature.json');requirements=scope['requirements']
    checks={'en':audit(english,requirements,literature,'en')}
    if checks['en']['status']!='PASS':
        atomic_json(directory/'requirements_check.json',checks)
        raise ValueError('Fresh English manuscript failed explicit publication requirements')
    if not translate:raise ValueError('Fresh final delivery requires both languages')
    context='fresh-review:'+scope['binding']
    workflow=directory/'reports/bilingual_workflow'
    def call(system,payload,role):
        answer=chat(system,{'translation_request':encode_context_payload(payload)},role)
        return {'text':answer,'finish_reason':state.get('last_finish_reason')}
    from evidence_conflicts import evidence_records
    from study_registry import load_registry
    evidence=evidence_records(load_registry(run))
    chinese=translate_tex(english,directory,call,context=context,state_directory=workflow,evidence=evidence)
    saved=read(workflow/'workflow.json');units=document_units(english,context)
    receipts=load_receipts(units,context,workflow,current_directory=workflow)
    if (saved.get('status')!='PASS' or saved.get('unresolved')
        or len(receipts)!=len(units) or any(r.get('accepted') is not True for r in saved['units'].values())):
        raise ValueError('Fresh translation has missing actual independent pair receipts')
    checks['zh']=audit(chinese,requirements,literature,'zh')
    atomic_json(directory/'requirements_check.json',checks)
    if checks['zh']['status']!='PASS':raise ValueError('Fresh Chinese manuscript failed explicit publication requirements')
    publication=directory/'publication';publication.mkdir(exist_ok=True)
    for language,text in [('en',english),('zh',chinese)]:
        target=publication/('review_'+language+'.tex')
        if target.is_file() and target.read_text(encoding='utf-8')!=text:raise ValueError('Fresh publication changed; prior outputs retained')
        target.write_bytes(text.encode('utf-8'))
    copy_dependencies(run/'output',publication,{'review_en.tex':english,'review_zh.tex':chinese})
    shutil.copyfile(run/'literature.json',publication/'literature.json')
    atomic_json(publication/'translation_provenance.json',{
        'english_sha256':hashlib.sha256(english.encode()).hexdigest(),
        'chinese_sha256':hashlib.sha256(chinese.encode()).hexdigest(),
        'fresh_scope_binding':scope['binding'],'bilingual_workflow_sha256':sha(workflow/'workflow.json'),
        'units':len(units),'actual_independent_pair_receipts':len(receipts),
        'expert_verified':False})
    export=package_bilingual(publication,output=directory/'portable_exports')
    outcome={'status':'EXPORTED_PENDING_VISUAL_REVIEW','fresh_scope_binding':scope['binding'],
        'science':science,'translation':{'status':'PASS','units':len(units),'accepted':len(receipts),
            'workflow_sha256':sha(workflow/'workflow.json')},'requirements':checks,'export':export,
        'visual_status':'PENDING','actual_visual_review_required':True,'final_delivery_complete':False}
    atomic_json(directory/'result.json',outcome)
    from visual_review import review_export,bind_call
    visual_directory=directory/'visual_review'
    visual=review_export(export,visual_directory,bind_call(chat,state,path,visual_directory),state,path)
    outcome['visual']=visual;outcome['visual_directory']=str(visual_directory)
    outcome['visual_status']=visual['status']
    if visual['status']=='MODEL_VISUAL_PASS':
        outcome=finalize_export(outcome,directory)
    else:outcome['status']=visual['status']
    atomic_json(directory/'result.json',outcome)
    report['fresh_delivery']=outcome
    return outcome


def finalize_export(outcome,directory):
    """Copy only the exact fully checked bilingual artifacts into final names."""
    from incremental_revision import _put
    from portable_export import verified_cache
    import fitz
    import zipfile
    visual=outcome.get('visual',{})
    if (visual.get('status')!='MODEL_VISUAL_PASS' or visual.get('all_actual_page_images_inspected') is not True
        or visual.get('reviewed_pages')!=visual.get('total_pages')):
        raise ValueError('Actual complete page-image visual pass required for final delivery')
    if (outcome.get('science',{}).get('scientific_status')!='ALL_NATIVE_MODEL_GATES_PASSED'
        or outcome.get('translation',{}).get('status')!='PASS'
        or any(outcome.get('requirements',{}).get(lang,{}).get('status')!='PASS' for lang in ['en','zh'])):
        raise ValueError('Every actual scientific, translation and publication gate is required')
    visual_root=Path(outcome['visual_directory'])
    if sha(visual_root/'manifest.json')!=visual['manifest_sha256'] or sha(visual_root/'workflow.json')!=visual['workflow_sha256']:
        raise ValueError('Actual visual review receipt changed')
    native=outcome['export'];export=verified_cache(native['directory'],native['binding'])
    if visual['pdfs']!={lang:{'path':Path(row['pdf']).resolve().relative_to(Path(export['directory']).resolve()).as_posix(),
                            'sha256':row['pdf_sha256'],'pages':row['pages']} for lang,row in export['clean_builds'].items()}:
        raise ValueError('Visual inspection is not bound to this exact bilingual PDF export')
    final=Path(directory)/'final';files={};pages={}
    for lang in ['en','zh']:
        row=export['clean_builds'][lang];source=Path(row['pdf'])
        if sha(source)!=row['pdf_sha256']:raise ValueError('Checked final PDF changed')
        with fitz.open(source) as doc:
            if len(doc)!=row['pages'] or not len(doc):raise ValueError('Checked final PDF is not openable or complete')
            pages[lang]=len(doc)
        name='Review_'+lang.upper()+'_Final.pdf';target=final/name
        _put(target,source.read_bytes());files[name]={'path':str(target),'sha256':sha(target)}
    archive=Path(export['zip'])
    if sha(archive)!=export['archive_sha256']:raise ValueError('Checked Overleaf archive changed')
    with zipfile.ZipFile(archive) as z:
        if not {'review_en.tex','review_zh.tex'}.issubset(z.namelist()) or z.testzip() is not None:raise ValueError('Portable bilingual archive is incomplete')
    target=final/'Overleaf_EN_ZH_Final.zip';_put(target,archive.read_bytes())
    files[target.name]={'path':str(target),'sha256':sha(target)}
    outcome.update(status='FINAL_ARTIFACTS_VERIFIED',final_delivery_complete=True,
        actual_visual_review_required=False,files=files,pdf_pages=pages,
        finished_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),expert_verified=False)
    atomic_json(final/'final_delivery_record.json',outcome)
    return outcome


def verify_completed(outcome,run):
    """Read-only verification for a completed-command replay; never call API."""
    from portable_export import verified_cache
    if outcome.get('status')!='FINAL_ARTIFACTS_VERIFIED' or outcome.get('final_delivery_complete') is not True:
        raise ValueError('Final fresh delivery is incomplete')
    required={'Review_EN_Final.pdf','Review_ZH_Final.pdf','Overleaf_EN_ZH_Final.zip'}
    if set(outcome.get('files',{}))!=required:raise ValueError('Final artifact inventory is incomplete')
    for row in outcome['files'].values():
        if sha(row['path'])!=row.get('sha256'):raise ValueError('Final artifact changed after actual verification')
    run=Path(run);state=read(run/'autonomous_state.json');assembly=read(run/'reports/assembly.json')
    science=validate_science(run,state,assembly)
    if science!=outcome['science']:raise ValueError('Final native scientific scope changed')
    workflow=run/'fresh_delivery/reports/bilingual_workflow/workflow.json'
    if sha(workflow)!=outcome['translation']['workflow_sha256']:raise ValueError('Final translation receipt changed')
    visual=outcome['visual'];visual_root=Path(outcome['visual_directory'])
    if (visual.get('status')!='MODEL_VISUAL_PASS' or visual.get('all_actual_page_images_inspected') is not True
        or sha(visual_root/'manifest.json')!=visual['manifest_sha256'] or sha(visual_root/'workflow.json')!=visual['workflow_sha256']):
        raise ValueError('Final actual page-image visual receipt changed')
    export=outcome['export'];verified_cache(export['directory'],export['binding'])
    publication=run/'fresh_delivery/publication'
    if any(sha(publication/('review_'+lang+'.tex'))!=export['native_source_sha256'][lang] for lang in ['en','zh']):
        raise ValueError('Final bilingual publication source changed')
    return True

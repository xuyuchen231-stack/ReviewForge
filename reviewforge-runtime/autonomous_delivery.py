"""Local delivery with independent build/translation budgets and no stale bilingual output."""
import hashlib
import re
import subprocess
from pathlib import Path
import time
import uuid
from execution_lease import effective_deadline
from reviewforge import atomic_json

def quarantine_stale_outputs(run):
    run=Path(run);out=run/'output'
    from delivery_checks import build_is_current
    import json
    current_english=False
    try:
        saved=json.loads((out/'reports/review_en_build.json').read_text(encoding='utf-8'))
        current_english=isinstance(saved,dict) and build_is_current(out,'review_en',saved)
    except (OSError,ValueError,TypeError):pass
    archived=[];archive=run/'stale_outputs'/uuid.uuid4().hex
    for path in [out/'review_zh.tex',out/'output/review_en.pdf',out/'output/review_zh.pdf',out/'translation_provenance.json',out/'reports/review_en_build.json',out/'reports/review_zh_build.json']:
        if current_english and path in (out/'output/review_en.pdf',out/'reports/review_en_build.json'):continue
        if path.exists():
            archive.mkdir(parents=True,exist_ok=True);target=archive/path.name
            path.replace(target);archived.append(str(target.relative_to(run)))
    return archived

def deliver_outputs(run,state,report,chat,translate=True,allow_refinement=True,source_ready=False):
    from reviewforge_v4 import compile_tex,generate_chinese_body
    run=Path(run);out=run/'output';out.mkdir(exist_ok=True)
    if (run/'reports/abstract_source_repair.json').exists():
        from abstract_source_repair import require_actual_source_clearance
        require_actual_source_clearance(run)
    report.setdefault('stale_outputs_quarantined',[]).extend(quarantine_stale_outputs(run))
    report['review_en_build']={'status':'SKIPPED','reason':'No accepted units or insufficient build budget'}
    report['review_zh_build']={'status':'SKIPPED','reason':'No current successful translation'}
    if not report['accepted_units'] and not source_ready:
        report['translation']='not_run_no_accepted_units';return report
    remaining=effective_deadline(state)-time.time()
    if remaining>30:
        from publication_export import canonicalize_references,prepare_two_column_export,reflow_wide_displays,mark_wide_material,reconcile_pdf_references
        original_blob=(out/'review_en.tex').read_bytes()
        source=(out/'review_en.tex').read_text(encoding='utf-8')
        original=source
        from publication_style import prose_lists,sorted_citation_groups
        import os
        if allow_refinement and os.environ.get('RF_MANUSCRIPT_REFINEMENT', '0') == '1':
            from editorial_refinement import audit,evidence_ledger,refine
            from autonomous_review import RunLock
            editorial=run/'editorial';editorial.mkdir(exist_ok=True)
            atomic_json(editorial/'audit.json',audit(source))
            evidence_ledger(run,editorial/'literature_evidence_ledger.csv')
            import shutil
            (out/'supplement').mkdir(exist_ok=True)
            for name in ('literature_evidence_ledger.csv','literature_evidence_summary.csv'):
                shutil.copyfile(editorial/name,out/'supplement'/name)
            # Reserve build time. Scientific acceptance remains unchanged by editorial review.
            previous_deadline=state.get('delivery_request_deadline')
            refinement_deadline=min(effective_deadline(state)-120,previous_deadline or float('inf'))
            state['delivery_request_deadline']=None if refinement_deadline==float('inf') else refinement_deadline
            try:
                with RunLock(editorial/'editorial.lock'):
                    report['editorial']=refine(source,editorial,chat,deadline=refinement_deadline,quality_workspace=run)
            except RuntimeError:
                report['editorial']={'status':'PAUSED','reason':'Editorial workspace busy; existing process retained'}
            finally:
                if previous_deadline is None:state.pop('delivery_request_deadline',None)
                else:state['delivery_request_deadline']=previous_deadline
            version=report['editorial'].get('versions',{}).get('condense')
            if report['editorial']['status']=='COMPLETE' and version:
                source=Path(version['path']).read_text(encoding='utf-8')
        source,report['prose_presentation']=prose_lists(source)
        citation_plan=run/'intro_citation_repairs.json'
        if citation_plan.exists():
            import json
            from citation_coverage import apply_verified_patches
            scope=Path(report.get('retention_run',run)).resolve()
            workspace=scope.parent.parent if scope.parent.name=='autonomous_runs' else scope
            source,report['intro_citation_repairs']=apply_verified_patches(source,json.loads(citation_plan.read_text(encoding='utf-8')),workspace)
        if state.get('include_planned_figures',True) and (run/'publication_figure_plan.json').exists() and r'\label{fig:rf-compact}' not in source:
            import json
            from publication_figures import add_planned_figures
            try:source,report['figures']=add_planned_figures(source,json.loads((run/'publication_figure_plan.json').read_text(encoding='utf-8')),out)
            except (ValueError,TypeError,ImportError,OSError) as exc:report['figures']={'status':'FAILED','reason':type(exc).__name__+': '+str(exc)[:200],'model_calls':0}
        from compact_publication import compact_figures,column_math
        from figure_adaptation import load_manifest,render_figure_view,require_figure_review,install_assets,adapted_compaction_report
        figure_manifest=load_manifest(run)
        if figure_manifest is not None:
            report['figure_adaptation_review']=require_figure_review(run,figure_manifest)
            source,report['figure_export_view']=render_figure_view(source,run,figure_manifest)
            install_assets(out,run,figure_manifest)
            report['compact_figure_policy']=adapted_compaction_report(source,run,figure_manifest)
            report['figures']={'status':'PASS','scope':'Source-bound reviewed figure delta; existing body approval unchanged'}
        else:
            source,report['compact_figure_policy']=compact_figures(source,out)
        source,column_math_count=column_math(source,out,effective_deadline(state))
        report['column_math_reflow']=column_math_count
        source,aliases=canonicalize_references(source);report['reference_aliases']=aliases
        source=sorted_citation_groups(source)
        multiline_count=column_math_count
        report['multiline_equations']={'changed':multiline_count,'policy':'single-column-first; algebra and labels preserved'}
        source=mark_wide_material(prepare_two_column_export(source))
        (out/'review_en.tex').write_bytes(source.encode('utf-8'))
        from scientific_quality import audit as scientific_audit,review_manuscript
        from study_registry import load_registry
        registry=load_registry(run)
        report['scientific_quality']={**scientific_audit(source,registry),'status':'NOT_SEMANTICALLY_REVIEWED'}
        if (run/'scientific_revision_policy.json').exists():
            import json
            def scientific_chat(system,payload,required,role):
                from reviewforge import extract_json
                response=chat(system,payload,role)
                data=extract_json(response) if isinstance(response,str) else response
                if required not in data:raise ValueError('Missing scientific review output')
                return data
            report['scientific_quality']=review_manuscript(source,registry,scientific_chat,out/'reports/scientific_quality')
            if report['scientific_quality']['status']!='PROVISIONAL_MODEL_PASS':
                report['translation']='not_run_scientific_revision_required'
                atomic_json(out/'scientific_quality.json',report['scientific_quality'])
                return report
        atomic_json(out/'scientific_quality.json',report['scientific_quality'])
        def build_current():
            return compile_tex(out,'review_en',reuse=True,timeout_seconds=int(max(1,min(600,effective_deadline(state)-time.time()-15))))
        report['review_en_build']=build_current()
        build=report['review_en_build'];layout=build.get('layout',{});adjustments=[]
        eligible=build.get('status')=='PASS' and not layout.get('unresolved') and not layout.get('missing_glyphs') and re.search(r'\\documentclass\s*\[[^]]*\btwocolumn\b[^]]*\]',source)
        if eligible and layout.get('overflows') and effective_deadline(state)-time.time()>30:
            source,count=column_math(source,out,effective_deadline(state))
            if count:
                source=mark_wide_material(source)
                (out/'review_en.tex').write_bytes(source.encode('utf-8'));adjustments.append('full_width_math_strips:'+str(count))
                report['review_en_build']=build_current();layout=report['review_en_build'].get('layout',{})
            tiny=layout.get('overflows',[])
            if report['review_en_build'].get('status')=='PASS' and tiny and not layout.get('unresolved') and not layout.get('missing_glyphs') and all(re.search(r'Overfull \\vbox \((\d+(?:\.\d+)?)pt',w) and float(re.search(r'Overfull \\vbox \((\d+(?:\.\d+)?)pt',w).group(1))<=8 for w in tiny) and effective_deadline(state)-time.time()>30:
                import math
                extra=max(3,math.ceil(max(float(re.search(r'Overfull \\vbox \((\d+(?:\.\d+)?)pt',w).group(1)) for w in tiny)))
                if extra>3:extra+=3  # Leave room for the output routine's baseline adjustment.
                source=source.replace(r'\begin{document}',r'\addtolength{\textheight}{'+str(extra)+'pt}'+'\n'+r'\begin{document}',1)
                (out/'review_en.tex').write_bytes(source.encode('utf-8'));adjustments.append('text_height_plus_'+str(extra)+'pt')
                report['review_en_build']=build_current()
        if source!=original:
            saved=run/'reports/layout_original_english.tex';saved.parent.mkdir(exist_ok=True);saved.write_bytes(original_blob)
            report['layout_adaptation']={'adjustments':adjustments,'original_sha256':hashlib.sha256(original_blob).hexdigest(),'export_sha256':hashlib.sha256(source.encode()).hexdigest(),'original_export':str(saved.relative_to(run)),'reason':'Requested columns preserved; wide material reflowed without changing math source.'}
            atomic_json(run/'reports/layout_adaptation.json',report['layout_adaptation'])
        if effective_deadline(state)-time.time()>30:
            source,report['review_en_build'],report['citation_order']=reconcile_pdf_references(out,source,report['review_en_build'],build_current,deadline=effective_deadline(state))
            if report['citation_order']['status'] not in ('PASS','NOT_APPLICABLE'):report['review_en_build']['delivery_ready']=False
        if report.get('layout_adaptation'):
            report['layout_adaptation']['export_sha256']=hashlib.sha256((out/'review_en.tex').read_bytes()).hexdigest()
            atomic_json(run/'reports/layout_adaptation.json',report['layout_adaptation'])
        from editorial_quality import acceptance_report
        pages=None
        pdf=out/(report['review_en_build'].get('pdf') or 'output/review_en.pdf')
        if pdf.is_file() and report['review_en_build'].get('status')=='PASS':
            try:
                import fitz
                with fitz.open(pdf) as document:pages=len(document)
            except (ImportError,OSError,ValueError):pass
        report['publication_acceptance']=acceptance_report(source,report['review_en_build'],report.get('citation_order',{}),pages,report.get('editorial',{}).get('citation_audit'))
        from study_registry import signature
        quality=report['scientific_quality']
        if quality['manuscript_sha256']!=signature(source):
            if (run/'scientific_revision_policy.json').exists():quality=review_manuscript(source,registry,scientific_chat,out/'reports/scientific_quality')
            else:quality={**scientific_audit(source,registry),'status':'NOT_SEMANTICALLY_REVIEWED'}
            report['scientific_quality']=quality
            atomic_json(out/'scientific_quality.json',quality)
        report['publication_acceptance']['scientific_quality']=quality
        report['publication_acceptance']['scientific_ready']=False
        report['publication_acceptance']['submission_ready']=False
        if (run/'scientific_revision_policy.json').exists() and quality['status']!='PROVISIONAL_MODEL_PASS':
            report['publication_acceptance']['delivery_ready']=False
        report['publication_acceptance']['planned_figures_status']=report.get('figures',{}).get('status','CHECKED' if 'figures' in report else 'NOT_CONFIGURED')
        if report['publication_acceptance']['planned_figures_status']=='FAILED':
            report['publication_acceptance'].update(technical_ready=False,delivery_ready=False)
        if report.get('prose_presentation',{}).get('status')!='PASS':
            report['publication_acceptance'].update(technical_ready=False,delivery_ready=False)
        report['review_en_build']['delivery_ready']=report['publication_acceptance']['delivery_ready']
        atomic_json(out/'publication_acceptance.json',report['publication_acceptance'])
        if report['publication_acceptance']['technical_ready']:
            report['overleaf']={'status':'PENDING_BILINGUAL_SOURCE_AND_COMPILE'}
    report['translation']='not_run_time_budget_or_disabled'
    if report.get('review_en_build',{}).get('status')=='FAILED':
        report['translation']='not_run_english_build_failed'
        return _compact_publication(run,out,report,chat)
    if report.get('prose_presentation',{}).get('status') in ('FAILED','NEEDS_REVIEW'):
        report['translation']='not_run_presentation_needs_revision'
        return _compact_publication(run,out,report,chat)
    if not translate or effective_deadline(state)-time.time()<=120:return _compact_publication(run,out,report,chat)
    remaining=effective_deadline(state)-time.time();build_reserve=min(600,max(30,remaining*.25))
    translation_deadline=effective_deadline(state)-build_reserve
    state['delivery_request_deadline']=None if translation_deadline==float('inf') else translation_deadline
    class API:
        def chat(self,system,user,role='writer'):return chat(system,{'translation_request':user},role)
    english=(out/'review_en.tex').read_text(encoding='utf-8')
    try:
        chinese=generate_chinese_body(API(),english,[],out,deadline=translation_deadline,context_workspace=run)
        from publication_style import prose_lists,sorted_citation_groups
        chinese,report['chinese_prose_presentation']=prose_lists(chinese)
        chinese=sorted_citation_groups(chinese)
        from compact_publication import compact_figures
        from figure_adaptation import load_manifest,localize_checked_figures,adapted_compaction_report
        figure_manifest=load_manifest(run)
        if figure_manifest is not None:
            chinese,report['checked_figure_localization']=localize_checked_figures(chinese,run,figure_manifest)
            report['chinese_compact_figure_policy']=adapted_compaction_report(chinese,run,figure_manifest)
            from publication_export import mark_wide_material
            chinese=mark_wide_material(chinese)
        else:
            chinese,report['chinese_compact_figure_policy']=compact_figures(chinese,out)
        (out/'review_zh.tex').write_bytes(chinese.encode('utf-8'))
        report['translation']='generated'
        atomic_json(out/'translation_provenance.json',{'english_sha256':hashlib.sha256(english.encode()).hexdigest(),'chinese_sha256':hashlib.sha256(chinese.encode()).hexdigest(),'expert_verified':False})
    except Exception as exc:
        report['translation']='incomplete';report['translation_error']=type(exc).__name__+': '+str(exc)[:250]
    finally:state.pop('delivery_request_deadline',None)
    if report['translation']=='generated' and effective_deadline(state)-time.time()>30:
        report['review_zh_build']=compile_tex(out,'review_zh',timeout_seconds=int(max(1,min(600,effective_deadline(state)-time.time()-15))))
        from publication_export import reconcile_pdf_references
        def build_chinese():return compile_tex(out,'review_zh',timeout_seconds=int(max(1,min(600,effective_deadline(state)-time.time()-15))))
        chinese,report['review_zh_build'],report['chinese_citation_order']=reconcile_pdf_references(out,chinese,report['review_zh_build'],build_chinese,deadline=effective_deadline(state),basename='review_zh')
        if report['chinese_citation_order'].get('status') not in ('PASS','NOT_APPLICABLE') or report.get('chinese_prose_presentation',{}).get('status')!='PASS':report['review_zh_build']['delivery_ready']=False
        atomic_json(out/'translation_provenance.json',{'english_sha256':hashlib.sha256(english.encode()).hexdigest(),'chinese_sha256':hashlib.sha256(chinese.encode()).hexdigest(),'formatting_after_translation':['prose_lists','numeric_citation_order'],'expert_verified':False})
    return _compact_publication(run,out,report,chat)


def _compact_publication(run,out,report,chat=None):
    import os
    if (Path(out)/'review_en.tex').is_file():
        import json
        from literature_expansion import coverage
        policy_path=Path(run)/'reference_policy.json'
        policy=json.loads(policy_path.read_text(encoding='utf-8')) if policy_path.is_file() else {}
        report['reference_coverage']=coverage(run,policy.get('minimum_cited',60),tex=(Path(out)/'review_en.tex').read_text(encoding='utf-8'))
        atomic_json(Path(out)/'reference_coverage.json',report['reference_coverage'])
        if policy.get('enforce') is True and not report['reference_coverage']['ready_for_requested_coverage']:
            report.setdefault('publication_acceptance',{}).update(delivery_ready=False,reference_coverage_ready=False)
            atomic_json(Path(out)/'publication_acceptance.json',report['publication_acceptance'])
            report['compact_results']={'status':'NOT_PUBLISHED','reason':'Explicit reference/evidence coverage requirement unmet; candidate metadata cannot replace cited primary evidence'}
            return report
    if any(report.get(key,{}).get('status')=='NEEDS_REVIEW' for key in ('compact_figure_policy','chinese_compact_figure_policy')):
        report['compact_results']={'status':'NOT_PUBLISHED','reason':'Ambiguous figure ownership requires review; author material preserved'}
        return report
    if (report.get('translation')=='generated' and all(report.get('review_'+lang+'_build',{}).get('status')=='PASS' for lang in ('en','zh'))
            and all((Path(out)/('review_'+lang+'.tex')).is_file() for lang in ('en','zh'))):
        from portable_export import package_bilingual
        try:report['overleaf']=package_bilingual(out)
        except (OSError,ValueError,RuntimeError,subprocess.TimeoutExpired) as exc:
            report['overleaf']={'status':'FAILED','reason':type(exc).__name__+': '+str(exc)[:350]}
            report['compact_results']={'status':'NOT_PUBLISHED','reason':'Portable bilingual source export failed; native accepted sources and budgets preserved'}
            return report
    from result_retention import publish_latest,prune_build_artifacts,compare_completed_versions
    try:
        report['compact_results']=publish_latest(run,report,output=out)
        if report['compact_results']['status']=='WAITING_FOR_IMPROVEMENT_REVIEW' and chat is not None:
            report['supersession_review']=compare_completed_versions(run,out,report,chat)
            report['compact_results']=publish_latest(run,report,output=out)
    except (OSError,ValueError) as exc:
        report['compact_results']={'status':'NOT_PUBLISHED','reason':type(exc).__name__}
    if report['compact_results']['status']=='PUBLISHED':
        try:report['build_cleanup']=prune_build_artifacts(out,remove_page_images=os.environ.get('RF_SAVE_PAGE_PREVIEWS','0')!='1')
        except OSError as exc:report['build_cleanup']={'status':'DEFERRED','reason':type(exc).__name__}
        try:
            import json
            from result_retention import _workspace
            workspace=_workspace(Path(report.get('retention_run',run)).resolve());policy=workspace/'retention_policy.json'
            if workspace.name=='workspace' and policy.exists() and json.loads(policy.read_text(encoding='utf-8')).get('compact_historical_workspaces') is True:
                from storage_cleanup import compact_storage
                report['historical_cleanup']=compact_storage(workspace.parent,execute=True,include_derived=False)
        except Exception as exc:report['historical_cleanup']={'status':'DEFERRED','reason':type(exc).__name__}
    return report

def copy_project_assets(workspace,output,tex):
    """Package referenced local dependencies, never recursively copy other manuscripts."""
    import re,shutil
    root=Path(workspace).resolve();output=Path(output);queue=[(tex,root)];seen=set();copied=[];missing=[]
    pattern=re.compile(r'\\(input|include|includegraphics|bibliography|documentclass|usepackage)(?:\s*\[[^\]]*\])?\s*\{([^{}]+)\}')
    graphic_dirs=[root]
    for block in re.findall(r'\\graphicspath\s*\{((?:\{[^{}]*\})+)\}',tex):
        graphic_dirs.extend(root/p for p in re.findall(r'\{([^{}]*)\}',block))
    while queue:
        body,base=queue.pop()
        for command,names in pattern.findall(body):
            for name in names.split(','):
                name=name.strip()
                if not name or '\\' in name:continue
                suffixes={'includegraphics':['','.pdf','.png','.jpg','.jpeg','.eps','.svg'],'bibliography':['','.bib'],'documentclass':['','.cls'],'usepackage':['','.sty']}.get(command,['','.tex'])
                roots=[base,root]+(graphic_dirs if command=='includegraphics' else [])
                found=next((p.resolve() for folder in roots for ext in suffixes if (p:=folder/(name+ext)).is_file() and p.resolve().is_relative_to(root)),None)
                if found is None:
                    if command not in ('usepackage','documentclass'):missing.append(name)
                    continue
                rel=found.relative_to(root)
                # Only publication assets belong in a source package, even if an
                # untrusted manuscript names a local configuration file as input.
                allowed={'.tex','.sty','.cls','.bib','.bbl','.bst','.pdf','.png','.jpg','.jpeg','.eps','.svg',''}
                if any(part.startswith('.') for part in rel.parts) or found.suffix.lower() not in allowed:
                    missing.append(name);continue
                if rel.as_posix() in {'review_en.tex','review_zh.tex','original.tex'}:continue
                if found in seen:continue
                seen.add(found);target=output/rel;target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(found,target)
                copied.append({'path':rel.as_posix(),'sha256':hashlib.sha256(found.read_bytes()).hexdigest()})
                if found.suffix.lower() in ('.tex','.sty','.cls'):queue.append((found.read_text(encoding='utf-8',errors='replace'),found.parent))
    return {'copied':copied,'missing':sorted(set(missing))}

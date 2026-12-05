"""One-command entry for prepared, checkpoint-bound ReviewForge tasks.

Inspection/preparation never constructs a provider. Completed tasks return their
verified artifacts; unfinished tasks use the existing formal execution route.
"""
import argparse
import copy
import hashlib
import json
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

from autonomous_review import RunLock
from incremental_revision import RevisionScope,file_sha,read
from incremental_workflow import runtime_fingerprint,job_worker_lock
from revision_delivery import RevisionDelivery
from reviewforge import atomic_json

ROOT=Path(__file__).resolve().parent


def _path(base,value):
    path=Path(value)
    return (path if path.is_absolute() else base/path).resolve()


def _load(directory):
    directory=Path(directory).resolve()
    profile_path=directory/'reviewforge_entry.json'
    profile=read(profile_path) if profile_path.is_file() else {}
    if profile and profile.get('version')!=1:raise ValueError('Unsupported entry profile version')
    original=_path(directory,profile['prepared_job']) if profile else directory
    manifest_path=original/'job.json'
    if not manifest_path.is_file():
        raise ValueError('A prepared ReviewForge job is required; no legacy or seven-chapter route is selected')
    manifest=read(manifest_path)
    if not all(key in manifest for key in ('scope_directory','scope_binding','scope_manifest_sha256','inputs','env_file')):
        raise ValueError('This is not a prepared incremental ReviewForge job')
    return directory,profile,original,manifest


def _validate(directory,profile,original,manifest):
    for row in manifest['inputs'].values():
        if file_sha(row['path'])!=row['sha256']:raise ValueError('Prepared input binding changed')
    scope=RevisionScope(manifest['scope_directory'])
    if (scope.manifest['scope_binding']!=manifest['scope_binding']
            or file_sha(scope.directory/'manifest.json')!=manifest['scope_manifest_sha256']):
        raise ValueError('Prepared scientific scope binding changed')
    delivery_value=(profile.get('delivery_directory') or manifest.get('existing_delivery_directory')
                    or manifest.get('delivery_directory'))
    delivery=_path(directory,delivery_value) if delivery_value else original/'delivery'
    if (delivery/'manifest.json').is_file():
        current=RevisionDelivery(delivery);current.verify()
        if (current.manifest['scope_binding']!=manifest['scope_binding']
                or Path(current.manifest['scope_directory']).resolve()!=scope.directory.resolve()):
            raise ValueError('Existing delivery belongs to a different scientific scope')
    elif profile.get('delivery_directory') or manifest.get('existing_delivery_directory'):
        raise ValueError('The explicitly bound delivery is missing')
    return scope,delivery


def _completed(profile,scope,delivery,base):
    proof=profile.get('completion')
    if not proof:
        if not (delivery/'scoped_final_delivery/result.json').is_file():
            return None
        from scoped_final_delivery import completed
        verified = completed(scope, RevisionDelivery(delivery))
        if not verified or verified.get('status') != 'FINAL_ARTIFACTS_VERIFIED':
            return None
        return {'status': 'COMPLETED',
                'outputs': {name: row['path'] for name, row in verified['files'].items()},
                'record': str(delivery/'scoped_final_delivery/result.json'),
                'completed_utc': verified['finished_utc'], 'network_calls': 0}
    if delivery is None:raise ValueError('Completed record has no current bound delivery')
    record_path=_path(base,proof['record_path'])
    if file_sha(record_path)!=proof.get('record_sha256'):raise ValueError('Completed record binding changed')
    bound={_path(base,key):value for key,value in proof.get('bindings',{}).items()}
    record=read(record_path)
    export_binding=record.get('export_binding','')
    if len(export_binding)!=64 or any(c not in '0123456789abcdef' for c in export_binding):
        raise ValueError('Completed export binding is invalid')
    packing_path=delivery/'portable_exports'/export_binding[:24]/'packaging_verification.json'
    required={delivery/'manifest.json',delivery/'publication_english.tex',delivery/'publication/review_zh.tex',
        delivery/'reports/bilingual_workflow/workflow.json',scope.directory/'manifest.json',scope.directory/'result.json',
        scope.directory/'output/review_en.tex',scope.directory/'autonomous_state.json',packing_path}
    if not required<=set(bound) or any(file_sha(path)!=checksum for path,checksum in bound.items()):
        raise ValueError('Completed result no longer matches the current source/checkpoint binding')
    workflow=read(delivery/'reports/bilingual_workflow/workflow.json')
    translation=record.get('translation',{})
    if (record.get('status')!='FINAL_ARTIFACTS_VERIFIED'
            or record.get('scope_binding')!=scope.manifest['scope_binding']
            or scope.state.get('status')!='model_review_passed'
            or record.get('scientific_scope',{}).get('all_actual_gates_passed') is not True
            or record.get('visual_inspection',{}).get('status')!='PASS'
            or translation.get('accepted')!=translation.get('units') or not translation.get('units')
            or translation.get('unresolved') or workflow.get('status')!='PASS'
            or workflow.get('unresolved') or len(workflow.get('units',{}))!=translation['units']
            or any(row.get('accepted') is not True for row in workflow['units'].values())):
        raise ValueError('Current scientific, bilingual and actual visual completion is unverified')
    expected={'Review_EN_Final.pdf','Review_ZH_Final.pdf','Overleaf_EN_ZH_Final.zip'}
    if set(record.get('files',{}))!=expected:raise ValueError('Completed record must identify exactly the final bilingual artifacts')
    packing=read(packing_path)
    if (packing.get('binding')!=export_binding
            or packing.get('native_source_sha256',{}).get('en')!=file_sha(delivery/'publication_english.tex')
            or packing.get('native_source_sha256',{}).get('zh')!=file_sha(delivery/'publication/review_zh.tex')
            or packing.get('archive_sha256')!=record['files']['Overleaf_EN_ZH_Final.zip']['sha256']
            or any(packing.get('clean_builds',{}).get(lang,{}).get('status')!='CLEAN_COMPILE_PASS'
                or packing['clean_builds'][lang].get('pdf_sha256')!=record['files'][f'Review_{lang.upper()}_Final.pdf']['sha256']
                for lang in ('en','zh'))):
        raise ValueError('Completed compiled export does not match the current source and final artifacts')
    outputs={}
    for name,row in record['files'].items():
        path=_path(record_path.parent,row['path'])
        if file_sha(path)!=row.get('sha256'):raise ValueError('Completed artifact hash changed')
        if name.endswith('.pdf'):
            import fitz
            language='en' if name=='Review_EN_Final.pdf' else 'zh'
            with fitz.open(path) as pdf:
                if pdf.is_encrypted or pdf.page_count!=record['pdf_pages'][language]:
                    raise ValueError('Completed PDF is unreadable or its page count changed')
        else:
            with zipfile.ZipFile(path) as archive:
                if archive.testzip() is not None or not {'review_en.tex','review_zh.tex'}<=set(archive.namelist()):
                    raise ValueError('Completed Overleaf archive is incomplete or corrupt')
        outputs[name]=str(path)
    return {'status':'COMPLETED','outputs':outputs,'network_calls':0,
            'completed_nzdt':record.get('completed_nzdt'),'record':str(record_path)}


def _code_files():
    files={Path('reviewforge-runtime')/p.name:p for p in ROOT.glob('*.py')}
    requirements=ROOT/'requirements.txt'
    if requirements.is_file():files[Path('reviewforge-runtime/requirements.txt')]=requirements
    resource=ROOT/'resources/portable_fonts_manifest.json'
    if not resource.is_file():raise ValueError('Portable font identity manifest is missing')
    files[Path('reviewforge-runtime/resources/portable_fonts_manifest.json')]=resource
    companion=ROOT.parent/'reviewforge/scripts'
    for p in companion.glob('*.py'):files[Path('reviewforge/scripts')/p.name]=p
    if not all(Path('reviewforge/scripts')/name in files for name in ('campaign_state.py','evidence_packet.py')):
        raise ValueError('Required companion scripts are missing from the installed runtime')
    return files


def _prepare(directory,profile,original,manifest,scope,delivery):
    files=_code_files();checks={path.as_posix():file_sha(source) for path,source in files.items()}
    identity=hashlib.sha256(json.dumps([str(original),file_sha(original/'job.json'),checks,
        str(delivery)],sort_keys=True).encode()).hexdigest()
    launch=directory/'standalone_runs'/identity[:24]
    native=copy.deepcopy(manifest)
    native.update(continuation_of={'job_manifest':str(original/'job.json'),'sha256':file_sha(original/'job.json')},
        worker_lock_path=str(job_worker_lock(original,manifest)),
        delivery_directory=str(delivery),parent_modified=False,paid_models=False,email=False,shutdown=False)
    if 'protocol_clarification' in profile:
        grant = profile['protocol_clarification']
        if set(grant) != {'authorization', 'proposal'} or 'protocol_clarification' in manifest:
            raise ValueError('Expected one standalone protocol clarification grant')
        native['protocol_clarification'] = {key: str(_path(directory, value)) for key, value in grant.items()}
        for key, value in native['protocol_clarification'].items():
            native['inputs']['clarification_' + key] = {'path': value, 'sha256': file_sha(value)}
    if 'translation_review_authorization' in profile:
        grant = _path(directory, profile['translation_review_authorization'])
        native['inputs']['translation_review_authorization'] = {
            'path': str(grant), 'sha256': file_sha(grant)}
    if (delivery/'manifest.json').is_file():
        native.update(existing_delivery_directory=str(delivery),
                      existing_delivery_manifest_sha256=file_sha(delivery/'manifest.json'))
    launch.mkdir(parents=True,exist_ok=True)
    for relative,source in files.items():
        target=launch/'source'/relative;target.parent.mkdir(parents=True,exist_ok=True)
        if target.exists() and file_sha(target)!=checks[relative.as_posix()]:
            raise ValueError('Frozen standalone runtime changed; preserve the prior launch')
        if not target.exists():shutil.copyfile(source,target)
    if any(file_sha(source)!=checks[relative.as_posix()] for relative,source in files.items()):
        raise ValueError('Installed code changed while freezing the continuation')
    frozen=launch/'source/reviewforge-runtime'
    native['runtime_files']=runtime_fingerprint(frozen)
    native['standalone_companion_files']={str(p.relative_to(launch/'source')).replace('\\','/'):file_sha(p)
        for p in (launch/'source/reviewforge/scripts').glob('*.py')}
    native['standalone_resource_files']={name:sha for name,sha in checks.items()
        if name.startswith('reviewforge-runtime/resources/')}
    worker=launch/'worker_entry.py'
    script="import sys\nfrom pathlib import Path\nsys.dont_write_bytecode=True\nHERE=Path(__file__).resolve().parent\nsys.path.insert(0,str(HERE/'source/reviewforge-runtime'))\nfrom standalone_launcher import run_prepared\nrun_prepared(HERE)\n"
    if worker.exists() and worker.read_text(encoding='utf-8')!=script:raise ValueError('Standalone worker changed')
    if not worker.exists():worker.write_text(script,encoding='utf-8')
    native['standalone_worker_sha256']=file_sha(worker)
    target=launch/'job.json'
    if target.exists():
        saved=read(target)
        # Delivery creation is progress in the original checkpoint, not a new
        # task identity or permission to rewrite an already frozen manifest.
        dynamic={'existing_delivery_directory','existing_delivery_manifest_sha256'}
        if ({k:v for k,v in saved.items() if k not in dynamic}
                != {k:v for k,v in native.items() if k not in dynamic}):
            raise ValueError('Prepared standalone continuation changed')
        if saved.get('existing_delivery_directory') and (
                saved['existing_delivery_directory']!=str(delivery)
                or file_sha(delivery/'manifest.json')!=saved.get('existing_delivery_manifest_sha256')):
            raise ValueError('Frozen existing delivery binding changed')
    else:atomic_json(target,native)
    return {'status':'PREPARED','launch_directory':str(launch),'worker_script':str(worker),
            'supervisor_script':str(frozen/'background_worker.py'),'network_calls':0}


def _operate(job_directory,prepare_run):
    directory,profile,original,manifest=_load(job_directory)
    lease=RunLock(job_worker_lock(original,manifest))
    try:lease.__enter__()
    except RuntimeError:return {'status':'RUNNING','job_directory':str(directory),'network_calls':0}
    try:
        scope,delivery=_validate(directory,profile,original,manifest)
        complete=_completed(profile,scope,delivery,directory)
        if complete:return complete
        if prepare_run:return _prepare(directory,profile,original,manifest,scope,delivery)
        return {'status':'READY','job_directory':str(directory),'prepared_job':str(original),
                'existing_delivery':str(delivery) if (delivery/'manifest.json').is_file() else None,
                'delivery_directory':str(delivery),'network_calls':0}
    finally:lease.__exit__(None,None,None)


def plan(job_directory):return _operate(job_directory,False)
def prepare(job_directory):return _operate(job_directory,True)


def run_prepared(job_directory):
    from incremental_workflow import execute_job
    job=Path(job_directory).resolve();manifest=read(job/'job.json')
    if file_sha(job/'worker_entry.py')!=manifest.get('standalone_worker_sha256'):
        raise ValueError('Frozen worker binding changed')
    actual={str(p.relative_to(ROOT.parent)).replace('\\','/'):file_sha(p)
        for p in (ROOT.parent/'reviewforge/scripts').glob('*.py')}
    if actual!=manifest.get('standalone_companion_files'):
        raise ValueError('Frozen companion scripts changed')
    for name,expected in manifest.get('standalone_resource_files',{}).items():
        relative=Path(name)
        if (relative.is_absolute() or '..' in relative.parts or
                file_sha(job/'source'/relative)!=expected):raise ValueError('Frozen public runtime resource changed')
    result=execute_job(job)
    print(json.dumps(result,ensure_ascii=False),flush=True)
    return result


def run(job_directory):
    result=prepare(job_directory)
    if result['status']!='PREPARED':return result
    subprocess.run([sys.executable,'-B','-X','utf8',result['worker_script']],cwd=result['launch_directory'],check=True)
    result.update(status=read(Path(result['launch_directory'])/'status.json')['status'])
    result['preparation_network_calls']=result.pop('network_calls')
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command',choices=['plan','prepare','run'])
    parser.add_argument('--job-directory',required=True)
    args=parser.parse_args()
    print(json.dumps(globals()[args.command](args.job_directory),ensure_ascii=True),flush=True)


if __name__=='__main__':main()

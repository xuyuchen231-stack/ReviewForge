"""Checkpointed literature revision through translation and actual clean export.

Preparation performs no provider request. Execution consumes only the existing
revision/translation reservations and the shared physical journal. Run this CLI
under background_worker/Task Scheduler to survive a disconnected chat client.
"""
import argparse,hashlib,json,os,time,traceback
from pathlib import Path

from reviewforge import CompatibleAPI,atomic_json,file_io_path,load_env
from incremental_revision import RevisionScope,prepare_revision,file_sha,read,_put


def runtime_fingerprint(directory):
    directory=Path(directory).resolve()
    return {p.name:file_sha(p) for p in sorted(directory.glob('*.py'))}


def configure_free_api(env_file,transport_root):
    """Keep secrets local; construct ONLY the configured free primary route."""
    from account_cycles import is_tokenharbor_free
    load_env(Path(env_file))
    os.environ.update(RF_TOKENHARBOR_ALLOW_PAID_FALLBACK='0',RF_TOKENHARBOR_PRIME_ACCOUNTS='0',
        RF_BILINGUAL_PROVIDER_POLICY='free-only',RF_TRANSLATION_PIPELINE='bounded',
        RF_MODEL_REQUEST_ROOT=str(transport_root))
    class FreeRevisionAPI(CompatibleAPI):
        def chat(self,system,user,role='writer'):
            models=[self.model,self.reviewer_model,self.fallback_model,getattr(self,'request_model',None)]
            if self.providers or not all(is_tokenharbor_free(self.base,m) for m in models if m):
                raise ValueError('Only the configured TokenHarbor free route is authorized')
            # Native checkpoint_call owns TransportTracker. Do not replace its
            # existing retry binding with a new per-attempt tracker here.
            return super().chat(system,user,role=role)
    api=FreeRevisionAPI(config=dict(os.environ))
    if not all(is_tokenharbor_free(api.base,m) for m in (api.model,api.reviewer_model,api.fallback_model)):
        raise ValueError('Primary route must use TokenHarbor free models')
    shared=Path.home()/'.reviewforge'
    if not all(path.resolve().is_relative_to(shared.resolve()) for path in
               (api.health_path,api.weekly_accounts.path,api.allowance_metadata.path)):
        raise ValueError('Preserve the existing shared account-health, weekly-cycle and allowance ledgers')
    api.transport_retry_root=Path(transport_root).resolve();api.transport_retry_cap=24
    api.max_tokens=max(api.max_tokens,8000)  # intact multi-paragraph delta, not a fragmentary rewrite
    api.preferred_provider='primary'
    return api


def prepare_scope_for_job(run,authorization,plan,evidence):
    auth=read(authorization)
    if auth.get('authorization')=='explicit_user_substantive_revision':
        from revision_successor import prepare_successor
        parent=RevisionScope(auth['parent_scope']['path'])
        if Path(parent.manifest['parent_run']).resolve()!=Path(run).resolve():
            raise ValueError('Successor job must name its actual original run')
        return prepare_successor(parent.directory,authorization,plan,evidence,auth['parent_delivery']['path'])
    return prepare_revision(run,authorization,plan,evidence)


def prepare_job(job,run,authorization,plan,evidence,bibliography,literature,assets,env_file,
                clarification_authorization=None,clarification_proposal=None):
    scope=prepare_scope_for_job(run,authorization,plan,evidence)
    from revision_delivery import bibliography as assemble_bibliography
    from manuscript_requirements import audit
    proposed=file_io_path(scope.directory/'baseline.tex').read_text(encoding='utf-8')
    for target in sorted(scope.manifest['targets'],key=lambda row:row['start'],reverse=True):
        proposed=proposed[:target['start']]+scope.state['revision_targets'][target['id']]['candidate']+proposed[target['end']:]
    library=read(literature)
    proposed=assemble_bibliography(proposed,file_io_path(bibliography).read_text(encoding='utf-8'),library)
    structural=audit(proposed,literature=library)
    if structural['status']!='PASS':raise ValueError('Offline revision preflight failed: '+','.join(structural['failures']))
    job=Path(job).resolve();job.mkdir(parents=True,exist_ok=True)
    inputs={name:{'path':str(Path(path).resolve()),'sha256':file_sha(path)} for name,path in
            [('bibliography',bibliography),('literature',literature),('assets',assets)]}
    manifest={'version':1,'scope_directory':str(scope.directory),'scope_binding':scope.manifest['scope_binding'],
        'scope_manifest_sha256':file_sha(scope.directory/'manifest.json'),'inputs':inputs,
        'env_file':str(Path(env_file).resolve()),'runtime_files':runtime_fingerprint(Path(__file__).parent),
        'parent_modified':False,'paid_models':False,'shutdown':False,'email':False}
    if bool(clarification_authorization)!=bool(clarification_proposal):
        raise ValueError('A clarification requires both the exact authorization and proposal')
    if clarification_authorization:
        from protocol_clarification import prepare_clarification
        prepare_clarification(scope.directory,clarification_authorization,clarification_proposal)
        manifest['protocol_clarification']={
            'authorization':str(Path(clarification_authorization).resolve()),
            'proposal':str(Path(clarification_proposal).resolve())}
        for name,path in manifest['protocol_clarification'].items():
            manifest['inputs']['clarification_'+name]={'path':path,'sha256':file_sha(path)}
    _put(job/'job.json',json.dumps(manifest,ensure_ascii=False,indent=2).encode('utf-8'))
    return {'status':'PREPARED_NO_API','scope':str(scope.directory),'job':str(job)}


def run_authorized_clarification(scope,manifest,api):
    grant=manifest.get('protocol_clarification')
    if not grant:return None
    from protocol_clarification import prepare_clarification
    clarification=prepare_clarification(scope.directory,grant['authorization'],grant['proposal'])
    return clarification.run(clarification.checkpoint_sender(api))


def job_worker_lock(job,manifest,_seen=None):
    """An upgraded launcher shares the predecessor's actual worker lock."""
    predecessor=manifest.get('continuation_of')
    if not predecessor:
        if manifest.get('worker_lock_path'):
            raise ValueError('An alternate worker lock requires a bound predecessor')
        return Path(job).resolve().parent/'literature_revision_worker.lock'
    original=Path(predecessor['job_manifest']).resolve()
    seen=set() if _seen is None else set(_seen)
    if original in seen or len(seen)>=32:raise ValueError('Cyclic continuation predecessor')
    seen.add(original)
    if (file_sha(original)!=predecessor['sha256']
            or read(original).get('scope_binding')!=manifest.get('scope_binding')):
        raise ValueError('Continuation predecessor or scope binding changed')
    expected=job_worker_lock(original.parent,read(original),seen)
    if Path(manifest.get('worker_lock_path','')).resolve()!=expected:
        raise ValueError('A continuation cannot replace the original worker lock')
    return expected


def job_delivery_path(job,manifest,scope):
    """Reuse the same native delivery and its cumulative translation budgets."""
    existing=manifest.get('existing_delivery_directory')
    destination=manifest.get('delivery_directory')
    if not existing and not destination:return Path(job).resolve()/'delivery'
    from revision_delivery import RevisionDelivery
    path=Path(existing or destination).resolve()
    if not existing:
        job_worker_lock(job,manifest)
        predecessor=Path(manifest['continuation_of']['job_manifest']).resolve()
        original=read(predecessor)
        allowed=Path(original.get('existing_delivery_directory') or original.get('delivery_directory') or predecessor.parent/'delivery').resolve()
        if path!=allowed:raise ValueError('A continuation cannot create a different delivery workspace')
        if not (path/'manifest.json').is_file():return path
    if existing and file_sha(path/'manifest.json')!=manifest.get('existing_delivery_manifest_sha256'):
        raise ValueError('Existing delivery manifest changed')
    delivery=RevisionDelivery(path)
    if (delivery.manifest['scope_binding']!=scope.manifest['scope_binding']
            or Path(delivery.manifest['scope_directory']).resolve()!=scope.directory):
        raise ValueError('Existing delivery belongs to a different scientific scope')
    return path


def execute_job(job):
    from autonomous_review import RunLock
    from revision_delivery import prepare_delivery,RevisionDelivery
    from request_accounting import usage_summary
    job=Path(job).resolve();manifest=read(job/'job.json')
    if runtime_fingerprint(Path(__file__).parent)!=manifest['runtime_files']:
        raise ValueError('Frozen runtime changed; preserve this job and prepare a new continuation phase on the same scope')
    for row in manifest['inputs'].values():
        if file_sha(row['path'])!=row['sha256']:raise ValueError('Bound revision delivery input changed')
    with RunLock(job_worker_lock(job,manifest)):
        # Mutable counters/checkpoints are read only after the original worker
        # lock is held, including when an older worker just finished.
        scope=RevisionScope(manifest['scope_directory'])
        if (scope.manifest['scope_binding']!=manifest['scope_binding'] or
                file_sha(scope.directory/'manifest.json')!=manifest['scope_manifest_sha256']):
            raise ValueError('Job scope binding changed')
        delivery_path=job_delivery_path(job,manifest,scope)
        started=time.time();journal=Path(scope.manifest['transport_root'])/'requests.jsonl'
        before=journal.read_bytes() if journal.is_file() else b''
        baseline={'started_epoch':started,'journal_prefix_bytes':len(before),
            'journal_prefix_sha256':hashlib.sha256(before).hexdigest(),'usage':usage_summary(journal)}
        # Keep every visit's accounting. A new phase never overwrites old costs.
        visits=job/'visits';visits.mkdir(exist_ok=True)
        number=len(list(visits.glob('*.json')))+1;visit=visits/('%04d.json'%number)
        atomic_json(visit,baseline)
        def status(stage,**fields):
            atomic_json(job/'status.json',dict(status=stage,worker_pid=os.getpid(),started_epoch=started,
                observed_epoch=time.time(),scope=str(scope.directory),shutdown=False,email_sent=False,**fields))
        try:
            # A genuine completed replay revalidates exact receipts/artifacts
            # before constructing a client or revisiting translation/export.
            if scope.state['status']=='model_review_passed' and (delivery_path/'manifest.json').is_file():
                from scoped_final_delivery import completed
                cached=completed(scope,RevisionDelivery(delivery_path))
                if cached is not None:
                    atomic_json(job/'final_delivery_result.json',cached)
                    status(cached['status'],delivery=str(delivery_path),elapsed_seconds=time.time()-started)
                    return cached
            api=configure_free_api(manifest['env_file'],scope.manifest['transport_root'])
            status('REVIEWING_CHANGED_PASSAGES')
            if manifest.get('protocol_clarification'):
                status('CLARIFYING_AUTHORIZED_REVIEW_RESULT')
                result=run_authorized_clarification(scope,manifest,api)
                atomic_json(job/'clarification_result.json',result)
                if result['status']!='model_review_passed':
                    status('NEEDS_ATTENTION',unresolved=['protocol_clarification']);return result
                scope=RevisionScope(scope.directory)
            if scope.state['status']!='model_review_passed':
                result=scope.run(scope.checkpoint_sender(api),repair=True,batch_size=3)
                atomic_json(job/'scientific_result.json',result)
                if result['status']!='model_review_passed':
                    status('NEEDS_ATTENTION',unresolved=result.get('unresolved',[]));return result
            scope=RevisionScope(scope.directory)
            status('TRANSLATING_GENUINE_CHANGES')
            if (delivery_path/'manifest.json').is_file():delivery=RevisionDelivery(delivery_path)
            else:
                assets=read(manifest['inputs']['assets']['path'])
                delivery=prepare_delivery(scope.directory,manifest['inputs']['bibliography']['path'],
                    manifest['inputs']['literature']['path'],directory=delivery_path,
                    assets=assets['assets'],figure_pairs=assets.get('figure_pairs'))
            grant = manifest['inputs'].get('translation_review_authorization')
            if grant:
                from translation_review_exception import review_authorized
                status('REVIEWING_AUTHORIZED_TRANSLATION_UNIT')
                units, _, _ = delivery.units_and_priors()
                reviewed = review_authorized(
                    units, delivery.manifest['parent_translation_context'], delivery.workflow,
                    read(grant['path']), delivery.sender(api))
                if reviewed['status'] != 'PASS':
                    status('NEEDS_ATTENTION', unresolved=reviewed['unresolved'])
                    return {'status': 'NEEDS_ATTENTION', 'unresolved': reviewed['unresolved']}
            translated=delivery.translate(delivery.sender(api));atomic_json(job/'translation_result.json',translated)
            status('COMPILING_BILINGUAL_AND_OVERLEAF')
            exported=delivery.export();atomic_json(job/'export_result.json',exported)
            status('REVIEWING_ACTUAL_PAGE_IMAGES',delivery=str(delivery.directory))
            from scoped_final_delivery import finish
            final=finish(scope,delivery,exported,api)
            atomic_json(job/'final_delivery_result.json',final)
            status(final['status'],delivery=str(delivery.directory),elapsed_seconds=time.time()-started)
            return final
        except Exception as exc:
            # Do not serialize provider error bodies, prompts or credentials.
            frames=[{'file':Path(f.filename).name,'line':f.lineno,'function':f.name}
                    for f in traceback.extract_tb(exc.__traceback__)]
            atomic_json(job/'failure.json',{'error_type':type(exc).__name__,'frames':frames,'epoch':time.time()})
            status('NEEDS_ATTENTION',error_type=type(exc).__name__)
            raise
        finally:
            raw=journal.read_bytes() if journal.is_file() else b''
            if hashlib.sha256(raw[:len(before)]).hexdigest()!=baseline['journal_prefix_sha256']:
                raise ValueError('Shared physical journal history changed')
            suffix=job/('visit_%04d_physical_suffix.jsonl'%number);suffix.write_bytes(raw[len(before):])
            baseline.update(ended_epoch=time.time(),elapsed_seconds=time.time()-started,
                new_physical_usage=usage_summary(suffix),cumulative_physical_usage=usage_summary(journal),
                parent_preserved=RevisionScope(scope.directory).verify())
            atomic_json(visit,baseline)


def main():
    p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest='command',required=True)
    prep=sub.add_parser('prepare')
    for name in ('job','run','authorization','plan','evidence','bibliography','literature','assets','env_file'):
        prep.add_argument('--'+name.replace('_','-'),required=True)
    for name in ('clarification_authorization','clarification_proposal'):
        prep.add_argument('--'+name.replace('_','-'))
    work=sub.add_parser('run');work.add_argument('--job',required=True)
    args=vars(p.parse_args());command=args.pop('command')
    result=prepare_job(**args) if command=='prepare' else execute_job(**args)
    print(json.dumps(result,ensure_ascii=True))

if __name__=='__main__':main()

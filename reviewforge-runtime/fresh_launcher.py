"""Freeze and launch new topic reviews without inventing a completed parent."""
import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

from autonomous_review import RunLock
from reviewforge import atomic_json
from standalone_launcher import _code_files
from fresh_preparation import input_files,digest,load

ROOT=Path(__file__).resolve().parent


def worker_is_active(directory):
    directory=Path(directory)
    for name in ('fresh_worker.lock','background.lock'):
        try:
            with RunLock(directory/name):pass
        except RuntimeError:return True
    return False


def _input(topic,literature_paths,manuscript_path,env_file):
    if not str(topic).strip():raise ValueError('A review topic is required')
    paths=[str(Path(p).resolve()) for p in literature_paths]
    manuscript=str(Path(manuscript_path).resolve()) if manuscript_path else None
    files=input_files(paths+([manuscript] if manuscript else []))
    env=Path(env_file or ROOT/'.env').resolve()
    if not env.is_file():raise ValueError('Configure the local free TokenHarbor API before starting; no key is copied into the task')
    return {'version':1,'topic':str(topic).strip(),'literature_paths':paths,'manuscript_path':manuscript,
        'input_files':{str(p):digest(p) for p in files},'env_file':str(env),
        'paid_models':False,'email':False,'shutdown':False,'window_mode':'until_complete'}


def prepare(job_directory,topic,literature_paths=(),manuscript_path=None,env_file=None,search_plan=None):
    job=Path(job_directory).resolve();job.mkdir(parents=True,exist_ok=True)
    invocation=_input(topic,literature_paths,manuscript_path,env_file)
    if search_plan:
        from review_search import search_plan as freeze_plan
        invocation['search_plan']=freeze_plan(topic,json.loads(Path(search_plan).read_text('utf-8-sig')))
    with RunLock(job/'fresh_entry.lock'):
        pointer=job/'fresh_entry.json'
        if pointer.exists():
            bound=load(pointer)
            if bound['invocation']!=invocation:raise ValueError('Bound fresh input or topic changed; preserve the original job and budgets')
            launch=Path(bound['launch_directory'])
            for name,sha in bound['runtime_files'].items():
                if digest(launch/'source'/name)!=sha:raise ValueError('Frozen fresh runtime changed')
            if digest(launch/'worker_entry.py')!=bound['worker_sha256']:raise ValueError('Frozen fresh worker changed')
        else:
            files=_code_files();checks={p.as_posix():digest(src) for p,src in files.items()}
            key=hashlib.sha256(json.dumps([invocation,checks],sort_keys=True).encode()).hexdigest()[:24]
            launch=job/'fresh_runs'/key;launch.mkdir(parents=True,exist_ok=True)
            for name,src in files.items():
                target=launch/'source'/name;target.parent.mkdir(parents=True,exist_ok=True)
                if target.exists() and digest(target)!=checks[name.as_posix()]:raise ValueError('Conflicting frozen source')
                if not target.exists():shutil.copyfile(src,target)
            if any(digest(src)!=checks[name.as_posix()] for name,src in files.items()):raise ValueError('Runtime changed during snapshot; no worker started')
            code="import sys\nfrom pathlib import Path\nsys.dont_write_bytecode=True\nHERE=Path(__file__).resolve().parent\nsys.path.insert(0,str(HERE/'source/reviewforge-runtime'))\nfrom fresh_launcher import run_prepared\nrun_prepared(HERE)\n"
            (launch/'worker_entry.py').write_text(code,encoding='utf-8')
            atomic_json(launch/'invocation.json',invocation)
            bound={'version':1,'invocation':invocation,'launch_directory':str(launch),
                'runtime_files':checks,'worker_sha256':digest(launch/'worker_entry.py')}
            atomic_json(pointer,bound)
    result={'status':'RUNNING' if worker_is_active(launch) else 'PREPARED',
        'launch_directory':str(launch),'worker_script':str(launch/'worker_entry.py'),
        'supervisor_script':str(launch/'source/reviewforge-runtime/background_worker.py'),'network_calls':0}
    if (launch/'status.json').exists():
        result['last_result']=load(launch/'status.json')
        if result['status']!='RUNNING' and result['last_result'].get('final_delivery_complete') is True:
            from fresh_review import status
            checked=status(launch/'workspace')
            if checked.get('final_delivery_complete') is not True:raise ValueError('Saved fresh completion is not bound to current verified artifacts')
            result.update(status='COMPLETED',outputs={name:row['path'] for name,row in checked['delivery']['files'].items()})
    return result


def run_prepared(launch_directory):
    from fresh_preparation import prepare as prepare_sources
    launch=Path(launch_directory).resolve();invocation=load(launch/'invocation.json')
    # Input identity is checked again after the single worker lock is held.
    with RunLock(launch/'fresh_worker.lock'):
        for name,sha in invocation['input_files'].items():
            if digest(name)!=sha:raise ValueError('Fresh input changed after launch preparation')
        atomic_json(launch/'status.json',{'status':'RESEARCH_PREPARATION','started_epoch':time.time(),
            'paid_models':False,'budgets_reset':False})
        try:
            from research_wait import ResearchCooldown,wait_until
            while True:
                try:
                    research=prepare_sources(launch,invocation['topic'],
                        literature_paths=invocation['literature_paths'],manuscript_path=invocation['manuscript_path'],
                        search_plan=invocation.get('search_plan'))
                    break
                except ResearchCooldown as cooldown:
                    wait_until(cooldown.retry_not_before_epoch,launch/'status.json')
            if research['status']!='PREPARED_UNACCEPTED':
                atomic_json(launch/'status.json',research);return research
            from fresh_review import run
            result=run(research['workspace'],manifest_path=launch/'research_inputs.json',env_file=invocation['env_file'])
            atomic_json(launch/'status.json',result)
            print(json.dumps(result,ensure_ascii=False),flush=True)
            return result
        except BaseException as exc:
            atomic_json(launch/'status.json',{'status':'BLOCKED_PRESERVED','error_type':type(exc).__name__,
                'error':str(exc),'paid_models':False,'budgets_reset':False,'ended_epoch':time.time()})
            raise


def run(job_directory,**kwargs):
    result=prepare(job_directory,**kwargs)
    if result['status'] in ('RUNNING','COMPLETED'):return result
    subprocess.run([sys.executable,'-B','-X','utf8',result['worker_script']],cwd=result['launch_directory'],check=True)
    return load(Path(result['launch_directory'])/'status.json')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command',choices=['prepare','run'])
    parser.add_argument('--job-directory',required=True);parser.add_argument('--topic',required=True)
    parser.add_argument('--literature-path',action='append',default=[]);parser.add_argument('--manuscript-path')
    parser.add_argument('--search-plan')
    parser.add_argument('--env-file');args=parser.parse_args()
    result=globals()[args.command](args.job_directory,topic=args.topic,literature_paths=args.literature_path,
        manuscript_path=args.manuscript_path,env_file=args.env_file,search_plan=args.search_plan)
    print(json.dumps(result,ensure_ascii=True),flush=True)


if __name__=='__main__':main()

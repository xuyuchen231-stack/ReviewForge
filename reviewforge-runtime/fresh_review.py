"""Run a prepared new-topic scientific review through original native gates.

Input discovery/outline preparation is separate from this source-bound native
controller. No accepted revision parent is invented for the first manuscript.
"""
import argparse
import datetime
import json
import time
from pathlib import Path

from reviewforge import atomic_json
from fresh_admission import FreshAdmission,prepare_scope,read,sha


def create(workspace,manifest_path,env_file=None):
    from autonomous_review import RunLock
    ws=Path(workspace).resolve()
    with RunLock(ws/'autonomous.lock'):
        admitted=FreshAdmission(ws,manifest_path)
        entry=ws/'fresh_execution.json'
        config={'version':1,'workspace':str(ws),'manifest_path':str(Path(manifest_path).resolve()),
                'admission_binding':admitted.state['fresh_review_scope']['binding'],
                'env_file':str(Path(env_file).resolve()) if env_file else None,
                'native_run':str(admitted.run),'free_only':True,'email':False,'shutdown':False}
        if entry.is_file():
            old=read(entry)
            if old!=config:raise ValueError('Fresh execution identity changed; original checkpoint retained')
        else:atomic_json(entry,config)
    return status(ws)


def status(workspace):
    ws=Path(workspace).resolve();entry=ws/'fresh_execution.json'
    if not entry.is_file():return {'status':'NOT_PREPARED','workspace':str(ws),'network_calls':0}
    config=read(entry);scope=prepare_scope(ws,config['manifest_path'])
    if config['admission_binding']!=scope['binding']:raise ValueError('Fresh execution binding changed')
    run=Path(config['native_run']);state=read(run/'autonomous_state.json')
    result=read(run/'fresh_delivery/result.json') if (run/'fresh_delivery/result.json').is_file() else None
    if result and result.get('final_delivery_complete'):
        from fresh_delivery import verify_completed
        verify_completed(result,run)
    return {'status':result['status'] if result else state.get('status','PREPARED'),
            'workspace':str(ws),'run_directory':str(run),'phase':state.get('phase'),
            'accepted_units':sum(t.get('status')=='completed' for t in state['tasks'].values()),
            'total_units':len(state['tasks']),'calls':state.get('calls',0),
            'requests_attempted':state.get('requests_attempted',0),'delivery':result,
            'final_delivery_complete':bool(result and result.get('final_delivery_complete')),'network_calls':0}


def run(workspace,manifest_path=None,env_file=None,api_factory=None):
    from autonomous_review import run_review
    from fresh_delivery import deliver
    from incremental_workflow import configure_free_api
    ws=Path(workspace).resolve();entry=ws/'fresh_execution.json'
    if not entry.is_file():
        if manifest_path is None:raise ValueError('Prepared fresh manifest required for first run')
        create(ws,manifest_path,env_file)
    config=read(entry)
    if manifest_path is not None and Path(manifest_path).resolve()!=Path(config['manifest_path']):raise ValueError('Fresh manifest path changed')
    if env_file is not None and str(Path(env_file).resolve())!=config.get('env_file'):raise ValueError('Fresh environment path changed')
    scope=prepare_scope(ws,config['manifest_path'])
    if scope['binding']!=config['admission_binding']:raise ValueError('Fresh execution source changed')
    current=status(ws)
    if current.get('final_delivery_complete'):
        # This check validates current sources, native receipts and exact final
        # files. Completion does not cause account probes or another worker.
        return read(ws/'fresh_execution_result.json') if (ws/'fresh_execution_result.json').is_file() else current
    started=time.time();report_path=ws/'fresh_execution_result.json'
    try:
        factory=api_factory or (lambda:configure_free_api(config['env_file'] or Path(__file__).with_name('.env'),ws/'physical_requests'))
        result=run_review(ws,max_visits=2,translate=True,api_factory=factory,
            admission=lambda current:FreshAdmission(current,config['manifest_path']),delivery_handler=deliver)
        report={'status':result.get('fresh_delivery',{}).get('status',result.get('status','INCOMPLETE')),
                'native_result':result,'elapsed_seconds':round(time.time()-started,3),
                'finished_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),
                'final_delivery_complete':result.get('fresh_delivery',{}).get('final_delivery_complete',False)}
        atomic_json(report_path,report);return report
    except Exception as exc:
        atomic_json(report_path,{'status':'INCOMPLETE','error_type':type(exc).__name__,'message':str(exc)[:1600],
                    'elapsed_seconds':round(time.time()-started,3),'checkpoint_preserved':True,
                    'final_delivery_complete':False})
        raise


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=['create','run','status'])
    parser.add_argument('--workspace',required=True);parser.add_argument('--manifest-path');parser.add_argument('--env-file')
    args=vars(parser.parse_args());action=args.pop('action')
    if action=='status':result=status(args['workspace'])
    elif action=='create':
        if not args['manifest_path']:parser.error('--manifest-path is required for create')
        result=create(**args)
    else:result=run(**args)
    print(json.dumps(result,ensure_ascii=False))


if __name__=='__main__':main()

"""Persist an interrupted in-progress visit; never allocate another visit or model send."""
import time

def remember_cooldown(state,key,error):
    from provider_errors import ProviderCooldown
    if not isinstance(error,ProviderCooldown):raise TypeError('Only typed provider cooldown can preserve a waiting stage')
    task=state['tasks'][key]
    if task.get('status') not in ('pending','retry'):raise ValueError('Only a pending or retry stage can wait; blocked/completed stages stay closed')
    task['cooldown_stage_cursor']={'visit':task['visits'],'stage':state.get('phase'),
        'source_sha256':state['master_source_sha256'],'retry_not_before_epoch':error.retry_not_before_epoch,
        'last_dispatch_count':error.dispatch_count,'last_request_binding':state.get('last_request_binding')}
    task['status']='retry';task['in_flight']=False

def resumable_key(state,at=None):
    now=time.time() if at is None else at
    for key,task in state['tasks'].items():
        cursor=task.get('cooldown_stage_cursor')
        if not cursor or task.get('status')!='retry':continue
        if cursor['source_sha256']!=state['master_source_sha256'] or cursor['visit']!=task.get('visits'):
            raise ValueError('Saved cooldown stage no longer binds this source/visit')
        if now>=cursor['retry_not_before_epoch']:return key
    return None

def clear_cursor(task):task.pop('cooldown_stage_cursor',None)

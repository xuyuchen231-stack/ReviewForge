"""Bounded same-process waits for typed, explicitly admitted provider cooldowns."""
import math,time
from provider_errors import ProviderCooldown,ProviderRetryLimit

def call_with_provider_wait(operation, *, deadline, on_wait, retry_state=None,
                            sleep=None, clock=None, max_rate_limit_dispatches=3, retry_ready=None, allow_network_wait=False):
    """Retry the identical operation after account cooldown; never parse error text.

    The caller may share retry_state across format attempts in one logical call.
    Every failed HTTP dispatch remains in the caller's journal/reservations.
    """
    sleep=time.sleep if sleep is None else sleep
    clock=time.time if clock is None else clock
    retry_state={} if retry_state is None else retry_state
    def budget():return deadline() if callable(deadline) else deadline
    def reported_budget():
        value=budget();return value if math.isfinite(value) else None
    while True:
        count=retry_state.get('rate_limit_dispatches',0)
        deferred_admitted=False
        grant=retry_state.get('deferred_retry')
        physical_mode=isinstance(grant,dict) and grant.get('continuation_mode')=='original_physical_budget'
        limit=24 if physical_mode else max_rate_limit_dispatches
        if count>=max_rate_limit_dispatches:
            # Source/journal/deadline binding is verified by the caller. Only
            # this narrow one-use grant may admit post-circuit transport work.
            grant=retry_state.get('deferred_retry')
            valid=(isinstance(grant,dict) and type(grant.get('baseline_rate_dispatches')) is int
                   and 3<=grant['baseline_rate_dispatches']<24
                   and max_rate_limit_dispatches<=grant['baseline_rate_dispatches']
                   and type(grant.get('max_additional_dispatches')) is int
                   and ((physical_mode and grant['baseline_rate_dispatches']<=count<24
                         and grant['max_additional_dispatches']==24-grant['baseline_rate_dispatches'])
                        or (not physical_mode and grant['baseline_rate_dispatches']==count and grant['max_additional_dispatches']==1))
                   and isinstance(grant.get('grant_binding'),str) and bool(grant['grant_binding'])
                   and type(grant.get('not_before_epoch')) in (int,float)
                   and math.isfinite(grant['not_before_epoch']))
            successful_recovery=(valid and grant.get('used') is True
                                 and (physical_mode or retry_state.get('success_at_count')==count))
            if not successful_recovery:
                if not valid or grant.get('used') is not False:raise ProviderRetryLimit(count,limit)
                until=grant['not_before_epoch']
                local_cooldown=ProviderCooldown(until,dispatch_count=0,category='account',subtype='rate_limit')
                while True:
                    now=clock();end=budget()-2
                    if now>=end:raise local_cooldown
                    if now>=until:break
                    delay=min(20,until-now,end-now)
                    on_wait({'status':'WAITING_FOR_PROVIDER','category':'account','subtype':'rate_limit',
                             'dispatch_count':0,'rate_limit_dispatches':count,
                             'retry_not_before_epoch':until,'original_budget_deadline':reported_budget(),
                             'observed_at_epoch':now,'wait_seconds':delay,
                             'grant_binding':grant['grant_binding']})
                    sleep(delay)
                # Persist consumption before invoking operation, even if its
                # response is an error. Never clear cumulative refusal counts.
                grant['used']=True
                grant['used_at_epoch']=clock()
                on_wait({'status':'RECOVERY_ADMITTED','category':'account','subtype':'rate_limit',
                         'dispatch_count':0,'rate_limit_dispatches':count,
                         'retry_not_before_epoch':until,'original_budget_deadline':reported_budget(),
                         'observed_at_epoch':clock(),'wait_seconds':0,
                         'grant_binding':grant['grant_binding']})
                deferred_admitted=True
        if deferred_admitted and clock()>=budget()-2:raise local_cooldown
        if physical_mode:
            last=retry_state.get('last_rate_limit',{})
            until=max(grant['not_before_epoch'],last.get('retry_not_before_epoch',0) if last.get('rate_limit_dispatches')==count else 0)
            while clock()<until:
                now=clock();end=budget()-2
                if now>=end:raise ProviderCooldown(until,dispatch_count=0,category='account',subtype='rate_limit')
                delay=min(20,until-now,end-now)
                on_wait({'status':'WAITING_FOR_PROVIDER','category':'account','subtype':'rate_limit',
                         'dispatch_count':0,'rate_limit_dispatches':count,'retry_not_before_epoch':until,
                         'original_budget_deadline':reported_budget(),'observed_at_epoch':now,'wait_seconds':delay,
                         'grant_binding':grant['grant_binding']})
                sleep(delay)
        if physical_mode and clock()>=budget()-2:raise ProviderCooldown(until,dispatch_count=0,category='account',subtype='rate_limit')
        try:
            result=operation()
            if deferred_admitted or physical_mode:retry_state['success_at_count']=count
            return result
        except ProviderCooldown as exc:
            network_wait=(allow_network_wait and exc.category in ('network','account') and exc.subtype is None and exc.dispatch_count==0)
            if exc.subtype!='rate_limit' and not network_wait:raise
            if network_wait:retry_state['network_cooldown_waits']=retry_state.get('network_cooldown_waits',0)+1
            count=retry_state.get('rate_limit_dispatches',0)
            if exc.dispatch_count:
                # Only one HTTP 429 produced this typed exception. Earlier
                # dispatches in this operation have separate transport evidence.
                count+=1
                retry_state['rate_limit_dispatches']=count
            # Keep the latest trusted cooldown even when the local circuit ends
            # before its next wait. A local refusal cap is not quota exhaustion.
            retry_state['last_network_cooldown' if network_wait else 'last_rate_limit']={'retry_not_before_epoch':exc.retry_not_before_epoch,
                'observed_at_epoch':clock(),'dispatch_count':exc.dispatch_count,
                'rate_limit_dispatches':count}
            if count>=limit:raise ProviderRetryLimit(count,limit) from exc
            observed=clock()
            until=exc.retry_not_before_epoch
            # A stale zero-dispatch admission must still yield, never hot loop.
            until=max(until,clock()+1)
            while True:
                now=clock();end=budget()-2
                if now>=end:raise
                if not network_wait and not physical_mode and retry_ready is not None and (exc.dispatch_count or now>observed) and retry_ready() is True:break
                if now>=until:break
                delay=min(20,until-now,end-now)
                on_wait({'status':'WAITING_FOR_PROVIDER','category':exc.category,
                         'subtype':exc.subtype,'dispatch_count':exc.dispatch_count,
                         'rate_limit_dispatches':count,
                         'retry_not_before_epoch':exc.retry_not_before_epoch,
                         'original_budget_deadline':reported_budget(),
                         'observed_at_epoch':now,'wait_seconds':delay})
                sleep(delay)
            if clock()>=budget()-2:raise

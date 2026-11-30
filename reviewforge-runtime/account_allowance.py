"""Explicit, read-only TokenHarbor allowance observations and safe refusal metadata.

Constructing a client/cache never performs network I/O. This cache cannot clear
account cooldowns or fabricate a first successful model request.
"""
import datetime,email.utils,hashlib,json,math,os,re,time,uuid
from pathlib import Path
from urllib.parse import urlsplit
import urllib.request

SAFE_CODES={'rate_limit_exceeded','spend_limit_exceeded','free_models_disabled',
            'free_allowance_exhausted','weekly_free_quota_exhausted','free_tier_exhausted','free_quota_exceeded',
            'invalid_api_key','unauthorized','authentication_error','email_verification_required',
            'model_not_found','model_capacity','model_overloaded','insufficient_quota','quota_exceeded'}

def safe_error_code(code):
    return code if isinstance(code,str) and code in SAFE_CODES else None

def explicit_free_exhaustion(status,data):
    if status not in (402,403,429):return False
    error=data.get('error',{}) if isinstance(data,dict) else {}
    if not isinstance(error,dict):return False
    if error.get('code') in {'free_allowance_exhausted','weekly_free_quota_exhausted','free_tier_exhausted','free_quota_exceeded'}:return True
    text=' '.join(str(error.get(k,'')) for k in ('code','type','message')).lower()
    return ("used this period's free allowance" in text or 'used this period’s free allowance' in text
            or (('free' in text or 'weekly' in text) and any(w in text for w in ('quota','allowance','period'))
                and any(w in text for w in ('exhaust','used up','deplet','allowance exceeded'))))

def retry_after_metadata(value,at=None):
    now=time.time() if at is None else float(at);delay=None;raw=None;basis='missing_or_invalid_header_bounded_default'
    if isinstance(value,str) and len(value)<=128 and all(32<=ord(c)<127 for c in value):
        item=value.strip()
        if re.fullmatch(r'\d+(?:\.\d+)?',item):
            number=float(item)
            if math.isfinite(number):delay=max(1,math.ceil(number));raw=item;basis='provider_retry_after_seconds'
        elif re.fullmatch(r'[A-Za-z]{3}, \d{2} [A-Za-z]{3} \d{4} \d{2}:\d{2}:\d{2} GMT',item):
            try:
                stamp=email.utils.parsedate_to_datetime(item).timestamp()
                if math.isfinite(stamp):delay=max(1,math.ceil(stamp-now));raw=item;basis='provider_retry_after_http_date'
            except (TypeError,ValueError,OverflowError):pass
    if delay is None:delay=60
    return {'retry_after':raw,'retry_after_seconds':delay,'provider_retry_not_before_epoch':now+delay,'retry_basis':basis}

def _epoch(value):
    if not isinstance(value,str) or len(value)>50:return None
    try:
        parsed=datetime.datetime.fromisoformat(value.replace('Z','+00:00'))
        if parsed.tzinfo is None:return None
        stamp=parsed.timestamp()
        return stamp if math.isfinite(stamp) else None
    except (ValueError,OverflowError):return None

def _slot(base,key):return hashlib.sha256((base.rstrip('/')+'\0'+key).encode()).hexdigest()

def _atomic(path,data):
    path.parent.mkdir(parents=True,exist_ok=True)
    temp=path.with_name(path.name+'.'+uuid.uuid4().hex+'.tmp')
    temp.write_text(json.dumps(data,ensure_ascii=True,indent=2),encoding='utf-8');temp.replace(path)

def persist_refusal(health_path,base,key,event,not_before=None):
    """Append safe current refusal fields without clearing an existing cooldown."""
    path=Path(health_path)
    data=json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
    slot=_slot(base,key);row=dict(data.get(slot,{}))
    fields={'http_status','category','code','observed_at_epoch','requested_model','status',
            'retry_after','retry_after_seconds','provider_retry_not_before_epoch','retry_basis'}
    row.update({k:v for k,v in event.items() if k in fields})
    if not_before is not None:row['retry_after_epoch']=max(row.get('retry_after_epoch',0),not_before)
    data[slot]=row;_atomic(path,data)
    return row

class AllowanceMetadata:
    def __init__(self,path=None):
        self.path=Path(path or os.environ.get('RF_ACCOUNT_ALLOWANCE_FILE',str(Path.home()/'.reviewforge/account_allowances.json')))
    def _load(self):
        if not self.path.exists():return {'version':1,'accounts':{}}
        data=json.loads(self.path.read_text(encoding='utf-8'))
        if not isinstance(data,dict) or not isinstance(data.get('accounts'),dict):raise ValueError('Invalid allowance metadata cache; existing file retained')
        return data
    def record(self,base,key,payload,observed_at=None):
        if not isinstance(payload,dict):raise ValueError('Allowance response must be an object')
        row={'observed_at_epoch':time.time() if observed_at is None else float(observed_at),'source':'provider_read_only_allowance_endpoint'}
        for name in ('exhausted','activated','models_enabled'):
            if type(payload.get(name)) is bool:row[name]=payload[name]
        used=payload.get('used_pct')
        if type(used) is int and 0<=used<=100:row['used_pct']=used
        for name in ('period_started_at','period_ends_at','reset_at'):
            if _epoch(payload.get(name)) is not None:row[name]=payload[name]
        row['models']=[m for m in payload.get('models',[]) if isinstance(m,str) and len(m)<=100
                       and re.fullmatch(r'[A-Za-z0-9_./:-]+',m) and not m.startswith(('thk_','sk-'))] if isinstance(payload.get('models'),list) else []
        if 'reset_at' in row:row['reset_at_epoch']=_epoch(row['reset_at'])
        data=self._load();data['accounts'][_slot(base,key)]=row;_atomic(self.path,data)
        return row
    def observation(self,base,key,max_age=300,at=None):
        now=time.time() if at is None else float(at);row=self._load()['accounts'].get(_slot(base,key),{})
        stamp=row.get('observed_at_epoch')
        return dict(row) if type(stamp) in (int,float) and 0<=now-stamp<=max_age else None
    def skip_reason(self,base,key,at=None):
        row=self.observation(base,key,at=at)
        if row and row.get('models_enabled') is False:return 'confirmed_free_models_disabled'
        if row and row.get('exhausted') is True:return 'confirmed_free_allowance_exhausted'
        return None
    def refresh(self,client,open_response,read_body,valid_header,deadline=None,only_indices=None,stale_only=False):
        base=urlsplit(client.base)
        if base.scheme!='https' or base.hostname not in ('tokenharbor.ai','api.tokenharbor.ai') or base.username or base.password:
            raise ValueError('Allowance lookup requires the configured TokenHarbor HTTPS origin')
        results=[]
        for index,key in enumerate(client.keys):
            if only_indices is not None and index not in only_indices:continue
            if deadline is not None and time.time()>=deadline:break
            error=valid_header(key)
            if error:results.append({'slot':index+1,'status':'invalid_authorization_header','reason':error});continue
            cached=self.observation(client.base,key)
            if stale_only and cached is not None:
                results.append({'slot':index+1,'status':'cached','metadata':cached});continue
            request=urllib.request.Request('https://tokenharbor.ai/api/cli/free-tier',headers={'Authorization':'Bearer '+key},method='GET')
            try:
                until=min(deadline if deadline is not None else float('inf'),time.time()+20)
                with open_response(request,timeout=max(.1,until-time.time())) as response:
                    payload=json.loads(read_body(response,until,20))
                row=self.record(client.base,key,payload)
                # A confirmed reset also orders non-exhausted accounts. Preserve
                # first-ever observations; zero usage never clears cooldowns.
                reset=row.get('reset_at_epoch')
                if reset and reset>time.time() and client.weekly_accounts is not None:
                    client.weekly_accounts.record_provider_reset(client.base,key,reset)
                    if row.get('exhausted') is True:client.weekly_accounts.exhausted(client.base,key)
                results.append({'slot':index+1,'status':'observed','metadata':row})
            except Exception as exc:
                results.append({'slot':index+1,'status':'lookup_failed','error_type':type(exc).__name__})
        return results

def main():
    import argparse
    parser=argparse.ArgumentParser(description='Explicit free read-only TokenHarbor metadata; no model request.')
    parser.add_argument('action',choices=('show','refresh'))
    parser.add_argument('--env',default=str(Path(__file__).with_name('.env')))
    parser.add_argument('--stale-only',action='store_true')
    args=parser.parse_args()
    from reviewforge import CompatibleAPI,load_env
    from account_cycles import is_tokenharbor_free
    load_env(Path(args.env));client=CompatibleAPI()
    if not all(is_tokenharbor_free(client.base,m) for m in (client.model,client.reviewer_model,client.fallback_model)):
        parser.error('Configured primary routes must all be TokenHarbor :free models')
    if args.action=='refresh':rows=client.refresh_allowance_metadata(deadline=time.time()+60,stale_only=args.stale_only)
    else:
        rows=[{'slot':i+1,'metadata':client.allowance_metadata.observation(client.base,key),'source':'local_cache_only'} for i,key in enumerate(client.keys)]
    print(json.dumps({'action':args.action,'model_calls':0,'accounts':rows},ensure_ascii=True))

if __name__=='__main__':main()

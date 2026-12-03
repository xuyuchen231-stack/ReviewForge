"""ReviewForge minimal autonomous writing engine (standard library)."""
from __future__ import annotations
from collections import deque
import datetime as dt
import hashlib
import math
import http.client
import json
import os
import re
from pathlib import Path
import subprocess
import tempfile
import time
import urllib.request
import urllib.error


def encode_model_payload(payload):
    """Remove JSON formatting whitespace only; preserve every payload value."""
    return json.dumps(payload,ensure_ascii=False,separators=(',',':'))


def file_io_path(path):
    """Keep public identities normal; use Win32 extended paths only for I/O."""
    value = str(Path(path).absolute())
    if os.name == 'nt' and not value.startswith('\\\\?\\'):
        value = '\\\\?\\UNC\\' + value[2:] if value.startswith('\\\\') else '\\\\?\\' + value
    return Path(value)


def atomic_json(path, obj):
    path = file_io_path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    # One private temporary file per writer; readers may briefly hold the
    # destination open without Windows FILE_SHARE_DELETE permission.
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent,
                                         prefix='.rf-', suffix='.tmp', delete=False) as stream:
            tmp = Path(stream.name)
            json.dump(obj, stream, ensure_ascii=False, indent=2)
            stream.flush()
            os.fsync(stream.fileno())
        for attempt in range(8):
            try:
                tmp.replace(path)
                break
            except PermissionError:
                if attempt == 7:
                    raise
                time.sleep(min(.5, .05 * 2**attempt))
    finally:
        if tmp is not None:
            try:tmp.unlink(missing_ok=True)
            except OSError:pass


def load_env(path):
    """Load local overrides, then persistent per-user configuration.

    Explicit process environment variables take priority. The project-local
    .env is supported for backward compatibility; the per-user config survives
    cloning, upgrading, or moving the repository.
    """
    paths = [Path(path), Path.home() / '.reviewforge' / 'credentials.env']
    for p in paths:
        if not p.is_file():
            continue
        for line in p.read_text(encoding='utf-8-sig').splitlines():
            if not line.strip() or line.lstrip().startswith('#') or '=' not in line:
                continue
            k, v = line.split('=', 1)
            if k.strip().startswith('RF_'):
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def validate_ledger(ledger, sources):
    """Verify quotation provenance, not semantic truth."""
    if not isinstance(ledger, list) or not ledger: return False, ['Missing claim ledger']
    index = {x['id']: x for x in sources if isinstance(x, dict) and 'id' in x}
    errors = []
    for n, claim in enumerate(ledger):
        if not isinstance(claim, dict): errors.append(f'{n}: invalid record'); continue
        sid = claim.get('source_id'); loc = claim.get('locator'); quote = claim.get('quote')
        if not claim.get('claim') or claim.get('status') != 'supported':
            errors.append(f'{n}: unresolved claim'); continue
        if not isinstance(quote, str) or len(quote.strip()) < 12:
            errors.append(f'{n}: missing meaningful quote'); continue
        src = index.get(sid)
        if not src or not any(e.get('locator') == loc and quote in e.get('text','') for e in src.get('excerpts',[]) if isinstance(e,dict)):
            errors.append(f'{n}: quote not anchored to source/locator')
    return not errors, errors


def extract_json(content):
    content = content.strip()
    if content.startswith('```'):
        lines = content.splitlines()
        if lines[-1].strip() == '```': content = '\n'.join(lines[1:-1])
    return json.loads(content)


class APIConnectTimeout(TimeoutError):
    """The HTTPS connection timed out before the request could be sent."""


def open_chat_response(request, timeout):
    deadline = time.monotonic() + timeout

    class ChatConnection(http.client.HTTPSConnection):
        def connect(self):
            self.timeout = max(.001, min(15, deadline - time.monotonic()))
            try:
                super().connect()
            except TimeoutError as exc:
                raise APIConnectTimeout() from exc
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise APIConnectTimeout()
            self.sock.settimeout(remaining)

    class ChatHandler(urllib.request.HTTPSHandler):
        def https_open(self, req):
            return self.do_open(ChatConnection, req)

    return urllib.request.build_opener(ChatHandler()).open(request, timeout=timeout)


def read_response_body(response,deadline,timeout):
    """Read chunks so gateway keepalive bytes cannot reset an overall request budget."""
    chunks=[]
    while True:
        remaining=deadline-time.time()
        if remaining<=0:raise TimeoutError('API response time budget reached')
        sock=getattr(getattr(getattr(response,'fp',None),'raw',None),'_sock',None)
        if sock is not None:sock.settimeout(max(.1,min(timeout,remaining)))
        reader=getattr(response,'read1',None) or response.read
        chunk=reader(65536)
        if not chunk:break
        chunks.append(chunk)
    return b''.join(chunks)

def authorization_key_error(key):
    """Reject a malformed credential locally without changing or exposing it."""
    if not isinstance(key,str) or not key:return 'empty_key'
    if any(ord(char)<=32 or 127<=ord(char)<=159 for char in key):
        return 'control_or_whitespace'
    try:key.encode('latin-1')
    except UnicodeEncodeError:return 'header_encoding'
    return None


class CompatibleAPI:
    def __init__(self,config=None):
        env=os.environ if config is None else config
        raw_keys = env.get('RF_API_KEYS', '')
        self.keys = [x.strip() for x in raw_keys.split(',') if x.strip() and x.strip() != 'replace_me']
        if not self.keys:
            self.keys = [env.get('RF_API_KEY', '')]
        self.key = self.keys[0]
        self.key_index = 0
        self.key_cooldowns = {}
        self.key_statuses = {}
        self.base = env.get('RF_BASE_URL','').rstrip('/')
        self.health_path = Path(os.environ.get('RF_ACCOUNT_HEALTH_FILE',str(Path.home()/'.reviewforge'/'account_health.json')))
        self.cooldown_seconds = max(60,int(os.environ.get('RF_ACCOUNT_COOLDOWN_SECONDS','36000')))
        try:
            health=json.loads(self.health_path.read_text(encoding='utf-8'))
        except FileNotFoundError:health={}
        for i,key in enumerate(self.keys):
            slot=hashlib.sha256((self.base+'\0'+key).encode()).hexdigest()
            until=health.get(slot,{}).get('retry_after_epoch',0)
            if until>time.time():self.key_cooldowns[i]=until;self.key_statuses[i]=health.get(slot,{}).get('status')
        self.model = env.get('RF_WRITER_MODEL',env.get('RF_MODEL','mimo-v2.6-flash:free'))
        self.reviewer_model = env.get('RF_REVIEWER_MODEL','deepseek-v4.1-flash:free')
        self.fallback_model = env.get('RF_FALLBACK_MODEL','deepseek-v4.1-flash:free')
        self.freeai_self_hosted_only=env.get('RF_FREEAI_SELF_HOSTED_ONLY')=='1'
        self.freeai_max_input_chars=min(60000,max(1000,int(env.get('RF_FREEAI_MAX_INPUT_CHARS','60000'))))
        from freeai_provider import is_freeai,allowed_freeai
        self.chat_path='/v1/chat/' if is_freeai(self.base) else None
        if is_freeai(self.base) and not allowed_freeai(self):raise ValueError('Free.ai requires explicitly enabled self-hosted-only qwen7b routing')
        self.beatapi_free_only=env.get('RF_BEATAPI_FREE_ONLY')=='1'
        self.beatapi_max_input_chars=min(120000,max(1000,int(env.get('RF_BEATAPI_MAX_INPUT_CHARS','120000'))))
        from beatapi_provider import is_beatapi,allowed_beatapi
        if is_beatapi(self.base) and not allowed_beatapi(self):raise ValueError('BeatAPI requires an explicitly enabled exact free-model allowlist')
        if not self.key or self.key == 'replace_me' or not self.base.startswith('https://') or not self.model:
            raise ValueError('Configure RF_API_KEY, HTTPS RF_BASE_URL, RF_MODEL in .env')
        from account_cycles import WeeklyAccounts,is_tokenharbor_free
        self.weekly_accounts=WeeklyAccounts() if any(is_tokenharbor_free(self.base,model) for model in (self.model,self.reviewer_model,self.fallback_model)) else None
        from account_allowance import AllowanceMetadata
        self.allowance_metadata=AllowanceMetadata()
        self.max_tokens = int(os.environ.get('RF_MAX_OUTPUT_TOKENS','2500'))
        self.provider_name=env.get('name','primary');self.providers=[];self.preferred_provider=None
        if config is None:
            path=Path(os.environ.get('RF_PROVIDER_FILE',str(Path.home()/'.reviewforge/providers.json')))
            if path.exists():
                profiles=json.loads(path.read_text(encoding='utf-8'))
                if not isinstance(profiles,dict) or not isinstance(profiles.get('providers'),list):raise ValueError('Invalid local provider profiles')
                self.providers=[CompatibleAPI(profile) for profile in profiles['providers'] if profile.get('enabled',True)]
                self.preferred_provider=profiles.get('preferred_provider')

    def refresh_allowance_metadata(self,deadline=None,only_indices=None,stale_only=False):
        """Explicit free read-only lookup; never a constructor or model probe."""
        if self.weekly_accounts is None:raise ValueError('Allowance lookup requires configured TokenHarbor free routes')
        return self.allowance_metadata.refresh(self,open_chat_response,read_response_body,
                                              authorization_key_error,deadline,only_indices,stale_only)

    def transport_admission(self,dispatch_count=0):
        """Pure local transport check; only typed dispatch counts prove no send."""
        from account_cycles import is_tokenharbor_free
        from provider_errors import ProviderCooldown
        if self.weekly_accounts is None or not is_tokenharbor_free(self.base,self.model):return
        now=time.time();waiting=[]
        for index,key in enumerate(self.keys):
            if authorization_key_error(key):continue
            metadata_block=self.allowance_metadata.skip_reason(self.base,key,at=now)
            if metadata_block=='confirmed_free_models_disabled':continue
            cooldown=self.key_cooldowns.get(index,0)
            if self.key_statuses.get(index)=='free_access_disabled' and cooldown>now:continue
            quota_blocked=self.weekly_accounts.blocked(self.base,key)
            quota_until=self.weekly_accounts.entry(self.base,key).get('exhausted_until',0) if quota_blocked else 0
            until=max(cooldown,quota_until)
            if metadata_block=='confirmed_free_allowance_exhausted':
                observation=self.allowance_metadata.observation(self.base,key,at=now)
                # Recheck after the 300-second observation expires, not an
                # invented weekly reset. Existing longer cooldowns still hold.
                until=max(until,observation['observed_at_epoch']+301)
                waiting.append((until,'quota',None))
                continue
            if until<=now:return
            category='quota' if quota_until>=cooldown and quota_blocked else ('network' if self.key_statuses.get(index)=='temporary_network_failure' else 'account')
            subtype='rate_limit' if dispatch_count==0 and category=='account' and self.key_statuses.get(index)=='temporary_rate_limit' else None
            waiting.append((until,category,subtype))
        if waiting:
            until,category,subtype=min(waiting,key=lambda row:row[0])
            raise ProviderCooldown(until,dispatch_count=dispatch_count,category=category,subtype=subtype)

    def allowed_rate_retry_ready(self):
        """Read-only local eligibility for another authorized free account; no probe."""
        from account_cycles import is_tokenharbor_free
        from provider_errors import ProviderCooldown
        models=(self.model,self.reviewer_model,self.fallback_model,getattr(self,'request_model',None))
        if self.weekly_accounts is None or not all(is_tokenharbor_free(self.base,model) for model in models if model is not None):return False
        try:
            self.transport_admission()
            now=time.time()
            for index,key in enumerate(self.keys):
                if authorization_key_error(key):continue
                if self.key_cooldowns.get(index,0)>now:continue
                if self.allowance_metadata.skip_reason(self.base,key):continue
                if self.weekly_accounts.blocked(self.base,key):continue
                return True
        except (ProviderCooldown,ValueError,OSError):
            return False
        return False

    def prime_free_accounts(self,deadline=None,only_indices=None):
        """Activate only unobserved free accounts; never call a paid route."""
        if self.weekly_accounts is None:return []
        from account_cycles import is_tokenharbor_free
        from account_allowance import explicit_free_exhaustion
        model=os.environ.get('RF_TOKENHARBOR_ACTIVATION_MODEL','deepseek-v4.1-flash:free')
        if not is_tokenharbor_free(self.base,model):raise ValueError('Account activation requires a TokenHarbor :free model')
        until=min(deadline if deadline is not None else float('inf'),time.time()+60);result=[]
        for index,key in enumerate(self.keys):
            if only_indices is not None and index not in only_indices:continue
            local_error=authorization_key_error(key)
            if local_error:
                result.append({'slot':index+1,'status':'invalid_authorization_header','reason':local_error})
                continue
            row=self.weekly_accounts.entry(self.base,key)
            if row.get('first_success_observed_at') is not None:continue
            if self.key_cooldowns.get(index,0)>time.time() or self.weekly_accounts.blocked(self.base,key):
                result.append({'slot':index+1,'status':'deferred_until_eligible'});continue
            if time.time()>=until-1:break
            body={'model':model,'messages':[{'role':'user','content':'Reply OK.'}],'max_tokens':32,'thinking':{'type':'disabled'}}
            request=urllib.request.Request(self.base+'/chat/completions',data=json.dumps(body).encode(),headers={'Authorization':'Bearer '+key,'Content-Type':'application/json'})
            started=time.time()
            try:
                with open_chat_response(request,timeout=max(.1,min(15,until-time.time()))) as response:data=json.loads(read_response_body(response,until,15))
                if not isinstance(data,dict) or not data.get('choices'):raise ValueError('Activation did not return a model completion')
                self.weekly_accounts.success(self.base,key,started);result.append({'slot':index+1,'status':'first_success_recorded'})
            except urllib.error.HTTPError as exc:
                try:detail=json.loads(exc.read(4096))
                except (ValueError,OSError):detail={}
                if explicit_free_exhaustion(exc.code,detail):self.weekly_accounts.exhausted(self.base,key,started,provider_data=detail)
                result.append({'slot':index+1,'status':'HTTP '+str(exc.code)})
            except (OSError,ValueError,TimeoutError):result.append({'slot':index+1,'status':'not_confirmed; retry_on_next_start'})
        return result

    def chat(self, system, user, role='writer'):
        if not self.providers:
            result=self._chat(system,user,role);self.last_provider=self.provider_name;return result
        timeout=getattr(self,'call_timeout',180);deadline=getattr(self,'deadline',None)
        until=min(deadline if deadline is not None else float('inf'),time.time()+timeout)
        from freeai_provider import available_for_input
        from beatapi_provider import available_for_input as beatapi_available
        failures=[];clients=[client for client in [self]+self.providers if available_for_input(client,system,user) and beatapi_available(client,system,user)]
        requested=getattr(self,'request_provider',None) or ('primary' if getattr(self,'request_stage',None) in ('preparation','coherence') else self.preferred_provider)
        if requested:clients.sort(key=lambda client:client.provider_name!=requested)
        try:
            for index,client in enumerate(clients):
                remaining=until-time.time()
                if remaining<=1:break
                client.call_timeout=max(1,remaining/(len(clients)-index));client.deadline=min(until,time.time()+client.call_timeout)
                if client is not self:
                    for attr in ('max_tokens','request_timeout','thinking_mode','reasoning_effort','transport_tracker'):
                        if hasattr(self,attr):setattr(client,attr,getattr(self,attr))
                try:result=client._chat(system,user,role)
                except ConnectionError as exc:
                    from provider_errors import ProviderCooldown
                    if isinstance(exc,ProviderCooldown) and exc.dispatch_count==0 and failures:
                        # A later route's local admission cannot prove that earlier
                        # failed routes in this chat dispatched nothing.
                        raise RuntimeError('API attempts failed: earlier provider route has unconfirmed dispatch; later route is cooling') from None
                    raise
                except (RuntimeError,TimeoutError) as exc:
                    from account_cycles import is_tokenharbor_free
                    if is_tokenharbor_free(client.base,client.model) and (
                        str(exc).startswith('Provider rate limit (429)') or
                        str(exc).startswith('TokenHarbor key spending cap')):
                        raise
                    failures.append(client.provider_name+': '+str(exc))
                    if index+1<len(clients):print('API provider unavailable; trying configured backup '+clients[index+1].provider_name+'.',flush=True)
                    continue
                for attr in ('last_model','last_key_slot','last_finish_reason','last_reasoning_chars','last_thinking_requested','last_usage'):
                    if hasattr(client,attr):setattr(self,attr,getattr(client,attr))
                self.last_provider=client.provider_name
                return result
        finally:
            self.call_timeout=timeout
            if deadline is None:self.__dict__.pop('deadline',None)
            else:self.deadline=deadline
        if failures and all('Provider rate limit (429)' in failure for failure in failures):
            delays=[int(match.group(1)) for failure in failures for match in [re.search(r'Retry-After:\s*(\d+)',failure)] if match]
            raise RuntimeError('Provider rate limit (429); respect Retry-After: '+str(min(delays) if delays else 60))
        raise RuntimeError('API attempts failed: '+'; '.join(failures or ['provider time budget reached']))

    def _chat(self, system, user, role='writer'):
        from freeai_provider import is_freeai,available_for_input
        freeai=is_freeai(self.base)
        from beatapi_provider import is_beatapi,available_for_input as beatapi_available
        beatapi=is_beatapi(self.base)
        if not beatapi_available(self,system,user):raise RuntimeError('BeatAPI request exceeds local input budget; input was not truncated or sent')
        if not available_for_input(self,system,user):raise RuntimeError('Free.ai request exceeds configured input budget; input was not truncated or sent')
        preferred = getattr(self,'request_model',None) or (self.reviewer_model if role == 'reviewer' else self.model)
        models = [preferred] + ([self.fallback_model] if self.fallback_model != preferred else [])
        if role=='reviewer' and self.model not in models:models.append(self.model)
        if getattr(self,'_reviewforge_vision',None) is not None:
            from multimodal_request import validate_model,VISION_MODELS
            validate_model(self.base,preferred)
            models=[model for model in models if model in VISION_MODELS]
        from account_cycles import is_tokenharbor_free,is_weekly_quota
        weekly=self.weekly_accounts
        if weekly is not None and is_tokenharbor_free(self.base,preferred):
            # Never turn an exhausted free allowance into paid usage.
            if os.environ.get('RF_TOKENHARBOR_ALLOW_PAID_FALLBACK')!='1':models=[model for model in models if model.endswith(':free')]
            eligible=weekly.ordered_eligible(self.base,self.keys,self.key_cooldowns)
            if eligible:self.key_index=eligible[0]
        failures = [];dispatches=0
        self.transport_admission()
        call_deadline=min(getattr(self,'deadline',float('inf')),time.time()+max(1,min(1800,getattr(self,'call_timeout',180))))
        for model_index,model in enumerate(models):
            # Leave time for configured fallback models instead of letting a
            # stalled first model spend the provider's entire request budget.
            model_deadline=min(call_deadline,time.time()+max(0,call_deadline-time.time())/(len(models)-model_index))
            from multimodal_request import user_content
            request_body={'model': model, 'messages': [{'role': 'system', 'content': system}, {'role': 'user', 'content': user_content(self,user,model)}], 'temperature': 0.2}
            if self.max_tokens is not None:request_body['max_tokens']=self.max_tokens
            effort=getattr(self,'reasoning_effort',None)
            thinking=getattr(self,'thinking_mode',None)
            supported=('deepseek-v4' in model.lower() or model.lower().split('/')[-1].removesuffix(':free')=='deepseek-flash')
            if thinking is not None and supported:
                if thinking not in ('enabled','disabled'):raise ValueError('DeepSeek coherence thinking mode must be enabled or disabled')
                request_body['thinking']={'type':thinking}
            if effort is not None and thinking!='disabled' and supported:
                if effort not in ('low','high','max'):raise ValueError('DeepSeek coherence reasoning effort must be low, high or max')
                request_body['reasoning_effort']=effort
            body=json.dumps(request_body).encode()
            if getattr(self,'_reviewforge_vision',None) is not None:
                from multimodal_request import MAX_BYTES
                if len(body)>MAX_BYTES:raise ValueError('Intact multimodal HTTP request exceeds 4 MiB')
            # Explicit user opt-in to independently authorized accounts.
            allow_rate_failover = os.environ.get('RF_ALLOW_RATE_LIMIT_FAILOVER') == '1'
            key_order = list(range(self.key_index, len(self.keys))) + list(range(0, self.key_index))
            if weekly is not None and is_tokenharbor_free(self.base,model):key_order=weekly.ordered_eligible(self.base,self.keys,self.key_cooldowns)
            retried_connect = False
            pending_keys = deque(key_order)
            while pending_keys:
                key_index = pending_keys.popleft()
                if time.time()>=model_deadline:break
                if self.key_cooldowns.get(key_index, 0) > time.time():
                    continue
                key = self.keys[key_index]
                local_error=authorization_key_error(key)
                if local_error:
                    failures.append('Invalid local Authorization header (key slot '+str(key_index+1)+'; '+local_error+')')
                    print('API account slot '+str(key_index+1)+' skipped before HTTP: invalid Authorization header ('+local_error+').',flush=True)
                    continue
                if weekly is not None and is_tokenharbor_free(self.base,model):
                    metadata_block=self.allowance_metadata.skip_reason(self.base,key)
                    if metadata_block:
                        failures.append(metadata_block+' (key slot '+str(key_index+1)+')')
                        print('TokenHarbor account slot '+str(key_index+1)+' skipped before HTTP: '+metadata_block+'.',flush=True)
                        continue
                if weekly is not None and is_tokenharbor_free(self.base,model) and weekly.blocked(self.base,key):continue
                endpoint='https://api.free.ai/v1/chat/' if freeai else self.base+'/chat/completions'
                req = urllib.request.Request(endpoint, data=body, headers={'Authorization': 'Bearer ' + key, 'Content-Type': 'application/json'}, method='POST')
                tracker=getattr(self,'transport_tracker',None)
                transport_token=tracker.reserve(model,key_index+1,self.provider_name) if tracker else None
                transport_usage={}
                try:
                    attempt_started=time.time()
                    attempt_deadline=min(model_deadline,time.time()+getattr(self,'request_timeout',150)) if getattr(self,'call_timeout',180)>180 else model_deadline
                    dispatches+=1
                    with open_chat_response(req, timeout=max(.001,min(getattr(self,'request_timeout',150),attempt_deadline-time.time()))) as resp:
                        raw = read_response_body(resp,attempt_deadline,getattr(self,'request_timeout',150))
                        if not raw.strip():raise ValueError('Empty upstream body; bytes='+str(len(raw)))
                        try:data=json.loads(raw)
                        except json.JSONDecodeError as error:raise ValueError('Invalid upstream JSON; bytes='+str(len(raw))+'; position='+str(error.pos)) from None
                    if isinstance(data,dict) and isinstance(data.get('usage'),dict):transport_usage=data['usage']
                    result = data['choices'][0]['message']['content']
                    if weekly is not None and is_tokenharbor_free(self.base,model):weekly.success(self.base,key,attempt_started)
                    if not isinstance(result, str) or not result.strip():
                        choice=data['choices'][0];message=choice.get('message',{})
                        raise ValueError('Empty API response; finish_reason='+str(choice.get('finish_reason','unknown'))+'; reasoning_chars='+str(len(message.get('reasoning_content') or message.get('reasoning') or '')))
                    self.key_index = key_index
                    self.last_finish_reason=data['choices'][0].get('finish_reason')
                    self.last_model=model
                    self.last_key_slot=key_index+1
                    self.last_reasoning_chars=len(data['choices'][0]['message'].get('reasoning_content') or data['choices'][0]['message'].get('reasoning') or '')
                    self.last_thinking_requested=request_body.get('thinking',{}).get('type')
                    usage=data.get('usage',{})
                    self.last_free_ai_usage={k:v for k,v in data.get('free_ai_usage',{}).items() if k in ('tokens_used','tokens_charged','source','model')} if isinstance(data.get('free_ai_usage'),dict) else {}
                    if beatapi:
                        self.key_cooldowns[key_index]=time.time()+61
                        self.key_statuses[key_index]='beatapi_free_minute_window'
                        try:health=json.loads(self.health_path.read_text(encoding='utf-8'))
                        except FileNotFoundError:health={}
                        slot=hashlib.sha256((self.base+'\0'+key).encode()).hexdigest()
                        health[slot]={'status':'beatapi_free_minute_window','retry_after_epoch':self.key_cooldowns[key_index]}
                        atomic_json(self.health_path,health)
                    self.last_usage={key:usage[key] for key in ('prompt_tokens','completion_tokens','total_tokens') if isinstance(usage,dict) and type(usage.get(key)) is int and usage[key]>=0}
                    if tracker:tracker.finish(transport_token,'RETURNED',transport_usage)
                    return result
                except urllib.error.HTTPError as exc:
                    elapsed = time.time() - attempt_started
                    print(f'API request failed: {model}: HTTP {exc.code} (provider {self.provider_name}, slot {key_index+1}, {elapsed:.1f}s)',flush=True)
                    if tracker:tracker.finish(transport_token,'REFUSED',transport_usage,http_status=exc.code)
                    if (freeai or beatapi) and exc.code in (402,429):
                        try:delay=max(60,int(exc.headers.get('Retry-After','3600')))
                        except (ValueError,TypeError):delay=3600
                        self.key_cooldowns[key_index]=time.time()+delay
                        self.key_statuses[key_index]='backup_quota_or_rate_limit'
                        try:health=json.loads(self.health_path.read_text(encoding='utf-8'))
                        except FileNotFoundError:health={}
                        slot=hashlib.sha256((self.base+'\0'+key).encode()).hexdigest()
                        health[slot]={'status':'backup_quota_or_rate_limit','retry_after_epoch':self.key_cooldowns[key_index]}
                        atomic_json(self.health_path,health)
                        failures.append('HTTP '+str(exc.code)+' (backup key slot '+str(key_index+1)+')')
                        continue
                    if weekly is not None and is_tokenharbor_free(self.base,model):
                        try:quota_detail=json.loads(exc.read(4096))
                        except (ValueError,OSError):quota_detail={}
                        detail=quota_detail.get('error',{}) if isinstance(quota_detail,dict) else {}
                        if not isinstance(detail,dict):detail={}
                        message=str(detail.get('message','')).lower()
                        category='provider_refusal'
                        for label,words in (('invalid_credentials',('invalid api key','invalid key','unauthorized','authentication')),
                                            ('account_disabled',('suspended','deactivated','account disabled')),
                                            ('access_restriction',('not allowed','not permitted','permission','access denied','forbidden')),
                                            ('payment_or_quota',('quota','allowance','billing','payment','balance','credits')),
                                            ('model_unavailable',('model not found','unsupported model','model unavailable'))):
                            if any(word in message for word in words):category=label;break
                        from account_allowance import safe_error_code,retry_after_metadata,persist_refusal,explicit_free_exhaustion
                        safe_code=safe_error_code(detail.get('code'))
                        refusal={'http_status':exc.code,'category':category,'code':safe_code,
                                 'observed_at_epoch':time.time(),'requested_model':model,
                                 **retry_after_metadata(exc.headers.get('Retry-After',''))}
                        self.last_refusal=refusal
                        persist_refusal(self.health_path,self.base,key,refusal)
                        if safe_code=='free_models_disabled':
                            self.key_cooldowns[key_index]=time.time()+300
                            self.key_statuses[key_index]='free_access_disabled'
                            try:health=json.loads(self.health_path.read_text(encoding='utf-8'))
                            except FileNotFoundError:health={}
                            slot=hashlib.sha256((self.base+'\0'+key).encode()).hexdigest()
                            health[slot]={**health.get(slot,{}),'status':'free_access_disabled',
                                          'retry_after_epoch':max(health.get(slot,{}).get('retry_after_epoch',0),self.key_cooldowns[key_index])}
                            atomic_json(self.health_path,health)
                            failures.append('free_models_disabled (key slot '+str(key_index+1)+')')
                            print('TokenHarbor account slot '+str(key_index+1)+' has not enabled free-model access; trying another configured account without changing consent settings.',flush=True)
                            continue
                        if explicit_free_exhaustion(exc.code,quota_detail):
                            self.key_cooldowns[key_index]=weekly.exhausted(self.base,key,provider_data=quota_detail);self.key_statuses[key_index]='weekly_free_quota_exhausted'
                            persist_refusal(self.health_path,self.base,key,{**refusal,'status':'weekly_free_quota_exhausted'},self.key_cooldowns[key_index])
                            print('TokenHarbor account slot '+str(key_index+1)+' free weekly allowance exhausted; trying the next configured account.',flush=True)
                            failures.append('Weekly free allowance exhausted (key slot '+str(key_index+1)+')');continue
                        if exc.code==429:
                            status='key_spend_cap' if safe_code=='spend_limit_exceeded' else 'temporary_rate_limit'
                            saved=persist_refusal(self.health_path,self.base,key,{**refusal,'status':status},refusal['provider_retry_not_before_epoch'])
                            self.key_cooldowns[key_index]=saved['retry_after_epoch'];self.key_statuses[key_index]=status
                            delay=max(1,math.ceil(saved['retry_after_epoch']-time.time()))
                            if status=='key_spend_cap':raise RuntimeError('TokenHarbor key spending cap reached; respect Retry-After: '+str(delay)) from None
                            from provider_errors import ProviderCooldown
                            raise ProviderCooldown(saved['retry_after_epoch'],dispatch_count=dispatches,category='account',subtype='rate_limit' if dispatches==1 else None) from None
                    if exc.code == 429:
                        retry = exc.headers.get('Retry-After', '')
                        if allow_rate_failover and len(self.keys) > 1:
                            # A 429 is temporary unavailability, not token exhaustion.
                            try:
                                delay = max(self.cooldown_seconds, int(float(retry)))
                            except (TypeError, ValueError):
                                delay = self.cooldown_seconds
                            self.key_cooldowns[key_index] = time.time() + delay
                            self.key_statuses[key_index] = 'temporary_rate_limit'
                            try:
                                health=json.loads(self.health_path.read_text(encoding='utf-8'))
                            except FileNotFoundError:health={}
                            slot=hashlib.sha256((self.base+'\0'+key).encode()).hexdigest()
                            health[slot]={'status':'temporary_rate_limit','retry_after_epoch':self.key_cooldowns[key_index]}
                            atomic_json(self.health_path,health)
                            print('API account slot '+str(key_index+1)+' temporarily rate-limited; trying another available account.',flush=True)
                            failures.append('HTTP 429 (key slot ' + str(key_index + 1) + ')')
                            continue
                        raise RuntimeError('Provider rate limit (429); respect Retry-After: ' + retry) from None
                    # Explicitly opt-in only for independently authorized,
                    # separately billed accounts. 402 is payment required.
                    if exc.code == 402 and os.environ.get('RF_ALLOW_BILLING_FAILOVER') == '1':
                        self.key_cooldowns[key_index]=time.time()+self.cooldown_seconds
                        self.key_statuses[key_index]='quota_unavailable'
                        try:health=json.loads(self.health_path.read_text(encoding='utf-8'))
                        except FileNotFoundError:health={}
                        slot=hashlib.sha256((self.base+'\0'+key).encode()).hexdigest()
                        health[slot]={'status':'quota_unavailable','retry_after_epoch':self.key_cooldowns[key_index]}
                        atomic_json(self.health_path,health)
                        print('API account slot '+str(key_index+1)+' quota unavailable (402); trying the next configured account.',flush=True)
                        failures.append('HTTP 402 (key slot ' + str(key_index + 1) + ')')
                        continue
                    failures.append(model + ': HTTP ' + str(exc.code))
                    break
                except Exception as exc:
                    cause = exc.reason if isinstance(exc, urllib.error.URLError) else exc
                    error_type = type(cause).__name__
                    if tracker:tracker.finish(transport_token,'FAILED',transport_usage,error_type=error_type)
                    elapsed = time.time() - attempt_started
                    attempt_detail = f'{model}: {error_type} (provider {self.provider_name}, slot {key_index+1}, {elapsed:.1f}s)'
                    print('API request failed: '+attempt_detail,flush=True)
                    if isinstance(cause, APIConnectTimeout) and not retried_connect and model_deadline-time.time()>1:
                        failures.append(attempt_detail)
                        retried_connect = True
                        pending_keys.appendleft(key_index)
                        time.sleep(.5)
                        continue
                    network_error=isinstance(exc,(TimeoutError,ConnectionError,urllib.error.URLError,http.client.HTTPException))
                    if network_error and len(self.keys)>1:
                        self.key_index=(key_index+1)%len(self.keys)
                        if weekly is not None and is_tokenharbor_free(self.base,model) and not isinstance(cause,APIConnectTimeout):
                            # Weekly priority is recomputed for every model and can
                            # otherwise immediately select the same failed key again.
                            # This is transport health only, never quota exhaustion.
                            until=time.time()+60
                            self.key_cooldowns[key_index]=until
                            self.key_statuses[key_index]='temporary_network_failure'
                            try:health=json.loads(self.health_path.read_text(encoding='utf-8'))
                            except FileNotFoundError:health={}
                            slot=hashlib.sha256((self.base+'\0'+key).encode()).hexdigest()
                            previous=health.get(slot,{})
                            until=max(until,previous.get('retry_after_epoch',0))
                            self.key_cooldowns[key_index]=until
                            health[slot]={**previous,'status':'temporary_network_failure','retry_after_epoch':until}
                            atomic_json(self.health_path,health)
                        print('API network failure on account slot '+str(key_index+1)+'; next route skips that failed account when alternatives are eligible.',flush=True)
                    detail=('; '+str(exc)) if isinstance(exc,ValueError) and str(exc).startswith(('Empty API response;','Empty upstream body;','Invalid upstream JSON;')) else ''
                    failures.append(attempt_detail+detail)
                    # An exhausted model output budget is not an account outage.
                    # Preserve time for another model instead of repeating it per key.
                    if detail.startswith('; Empty API response; finish_reason=length;'):break
                    if detail:continue
                    break
        self.transport_admission(dispatch_count=dispatches)
        if weekly is not None and all(weekly.blocked(self.base,key) for key in self.keys):
            retry=max(1,int(min(weekly.entry(self.base,key)['exhausted_until'] for key in self.keys)-time.time())+1)
            raise RuntimeError('Provider weekly free allowance exhausted (429); respect Retry-After: '+str(retry))
        if weekly is not None and not weekly.ordered_eligible(self.base,self.keys,self.key_cooldowns):
            now=time.time()
            available_at=[max(self.key_cooldowns.get(i,0),weekly.entry(self.base,key).get('exhausted_until',0)) for i,key in enumerate(self.keys)]
            retry=max(1,int(min(available_at)-now)+1)
            if any(self.key_statuses.get(i)=='free_access_disabled' and self.key_cooldowns.get(i,0)>now for i in range(len(self.keys))):
                raise RuntimeError('TokenHarbor free_models_disabled: no eligible free-enabled account is available; account opt-in may be required')
            if any(self.key_statuses.get(i)=='temporary_network_failure' and self.key_cooldowns.get(i,0)>now for i in range(len(self.keys))):
                raise ConnectionError('Configured accounts are temporarily in network cooldown; respect Retry-After: '+str(retry))
            raise RuntimeError('Provider rate limit (429); respect Retry-After: '+str(retry))
        if self.keys and all(self.key_cooldowns.get(i,0)>time.time() and self.key_statuses.get(i)=='quota_unavailable' for i in range(len(self.keys))):
            raise RuntimeError('API attempts failed: all configured account quotas unavailable (402); checkpoint retained.')
        if (failures and all('HTTP 429' in f for f in failures)) or (not failures and self.key_cooldowns and all(self.key_cooldowns.get(i,0)>time.time() for i in range(len(self.keys)))):
            active_cooldowns=[until for until in self.key_cooldowns.values() if until>time.time()]
            delay = max(60, int(min(active_cooldowns) - time.time())+1) if active_cooldowns else 60
            raise RuntimeError('Provider rate limit (429); respect Retry-After: ' + str(delay))
        raise RuntimeError('API attempts failed: ' + '; '.join(failures))


def git_commit(workspace, message):
    try:
        if not (workspace/'.git').exists():
            subprocess.run(['git','init'], cwd=workspace, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10, check=True)
        subprocess.run(['git','add','revisions','reports'], cwd=workspace, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10, check=True)
        subprocess.run(['git','-c','user.name=ReviewForge','-c','user.email=reviewforge@localhost','commit','-m',message], cwd=workspace, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15, check=False)
    except (OSError, subprocess.SubprocessError):
        pass


def run(workspace, hours=9, minutes=None, resume=False, dry_run=False):
    workspace = Path(workspace).resolve()
    workspace.mkdir(parents=True, exist_ok=True)
    state_file = workspace/'state.json'
    source_file = workspace/'sources.json'
    manuscript_file = workspace/'manuscript.md'
    if not manuscript_file.exists() or not source_file.exists(): raise FileNotFoundError('Provide manuscript.md and sources.json')
    sources = json.loads(source_file.read_text(encoding='utf-8'))
    if not isinstance(sources,list): raise ValueError('sources.json must be an array')
    if not dry_run and not sources: raise ValueError('Real run requires nonempty evidence sources.json')
    original = manuscript_file.read_text(encoding='utf-8')
    original_hash = hashlib.sha256(original.encode()).hexdigest()
    duration = (minutes/60 if minutes is not None else hours)*3600
    if resume:
        if not state_file.exists(): raise FileNotFoundError('No checkpoint to resume')
        state = json.loads(state_file.read_text(encoding='utf-8'))
        if state['original_sha256'] != original_hash: raise ValueError('Original changed; refuse unsafe resume')
    else:
        if state_file.exists(): raise FileExistsError('Existing run; use --resume or move workspace/state.json')
        state = {'started':time.time(),'deadline':time.time()+duration,'original_sha256':original_hash,'iteration':0,'calls':0,'no_improve':0,'best_file':'manuscript.md','history':[]}
        atomic_json(state_file,state)
    (workspace/'revisions').mkdir(exist_ok=True)
    (workspace/'reports').mkdir(exist_ok=True)
    if dry_run:
        atomic_json(workspace/'reports/dry_run.json', {'valid':True,'deadline':state['deadline'],'sources':len(sources)})
        return state
    api = CompatibleAPI()
    max_calls = int(os.environ.get('RF_MAX_CALLS','120'))
    while time.time() < state['deadline'] and state['calls']+2 <= max_calls and state['no_improve'] < 3:
        current = (workspace/state['best_file']).read_text(encoding='utf-8')
        i = state['iteration'] + 1
        evidence = json.dumps(sources, ensure_ascii=False)
        instructions = ('You are an academic review author. Return ONLY JSON with keys manuscript (complete Markdown), '
                        'ledger (nonempty array of objects with claim,source_id,locator,quote,status), '
                        'change_summary. Only use the supplied source excerpts; quote EXACT verbatim substrings. '
                        'Every modified/new empirical claim must appear in ledger. Preserve unsupported existing '
                        'claims unchanged rather than invent evidence. Improve critical synthesis and substantive argument. '
                        'Do not add any new citations outside the provided source IDs. Keep the entire manuscript.')
        review_sys = ('You are a strict independent scientific reviewer. Return ONLY JSON: '
                      '{"accept": boolean, "major_issues": [strings], "rationale": string}. '
                      'Reject if citation/claim mismatches, unsupported extrapolation, regressions, '
                      'or no substantive improvement. Review excerpt-grounded claims critically.')
        try:
            proposal = extract_json(api.chat(instructions, json.dumps({'manuscript':current,'sources':sources,'task':'Deep writing: solve one substantive synthesis weakness.'},ensure_ascii=False), role='writer'))
            state['calls'] += 1
            draft = proposal['manuscript']; ledger = proposal['ledger']
            if not isinstance(draft,str) or len(draft.strip()) < 30: raise ValueError('Invalid manuscript')
            ok, errors = validate_ledger(ledger,sources)
            if not ok:
                verdict = {'accept':False,'major_issues':errors,'rationale':'Deterministic evidence gate rejected revision'}
            else:
                verdict = extract_json(api.chat(review_sys, json.dumps({'before':current,'after':draft,'ledger':ledger,'sources':sources},ensure_ascii=False), role='reviewer'))
                state['calls'] += 1
            accepted = bool(ok and verdict.get('accept') is True and draft != current)
            report = {'iteration':i,'accepted':accepted,'summary':proposal.get('change_summary',''),'evidence_errors':errors,'review':verdict,'ledger':ledger}
            atomic_json(workspace/f'reports/iteration_{i:04}.json',report)
            if accepted:
                relative = f'revisions/revision_{i:04}.md'
                (workspace/relative).write_text(draft,encoding='utf-8')
                state['best_file'] = relative
                state['no_improve'] = 0
            else:
                state['no_improve'] += 1
            state['history'].append({'iteration':i,'accepted':accepted,'file':state['best_file']})
        except Exception as e:
            state['no_improve'] += 1
            atomic_json(workspace/f'reports/error_{i:04}.json',{'error':str(e),'type':type(e).__name__})
            state['history'].append({'iteration':i,'accepted':False,'error':type(e).__name__})
        state['iteration'] = i
        atomic_json(state_file,state)
        git_commit(workspace,f'ReviewForge iteration {i}')
    atomic_json(workspace/'reports/final.json',{'best_file':state['best_file'],'iterations':state['iteration'],'calls':state['calls'],'finished':dt.datetime.now(dt.timezone.utc).isoformat(),'remaining_unverified':'Requires human audit of all claims and source text'})
    return state

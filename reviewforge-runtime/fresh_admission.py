"""One-time admission and exact response recovery for a genuinely new review.

This is not a forensic continuation grant or an accepted revision parent.
Its immutable scope starts with zero model expenditure once, then preserves it.
"""
import hashlib
import json
import time
from pathlib import Path

from reviewforge import atomic_json


POLICY='fresh-review-native-v1'


def read(path):return json.loads(Path(path).read_text(encoding='utf-8'))
def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def canonical(value):return hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode('utf-8')).hexdigest()


def source_files(workspace):
    ws=Path(workspace).resolve()
    required=['review_en.tex','literature.json','evidence_ledger.json','scientific_revision_policy.json']
    for name in required:
        if not (ws/name).is_file():raise ValueError('Fresh task is missing '+name)
    files={name:sha(ws/name) for name in required}
    for name in ['references.bib','review_topic.txt','publication_figure_plan.json','translation_glossary.json','reference_policy.json',
                 'author_manuscript.txt','author_manuscript_provenance.json','author_manuscript_pages.json']:
        if (ws/name).is_file():files[name]=sha(ws/name)
    for path in sorted((ws/'sources').rglob('*')) if (ws/'sources').is_dir() else []:
        if path.is_file():files[path.relative_to(ws).as_posix()]=sha(path)
    return files


def prepare_scope(workspace,manifest_path):
    ws=Path(workspace).resolve();manifest=Path(manifest_path).resolve()
    supplied=read(manifest)
    if not supplied.get('topic') and not (ws/'review_topic.txt').is_file():raise ValueError('A review topic is required')
    path=ws/'fresh_admission.json'
    scope={'version':1,'policy':POLICY,'workspace':str(ws),'manifest_path':str(manifest),
           'manifest_sha256':sha(manifest),'source_files':source_files(ws),
           'requirements':supplied.get('requirements',{}),'free_only':True,
           'scientific_caps':{'writer':2,'reviewer':4},'translation_caps':{'writer':2,'reviewer':2},
           'physical_caps':{'total':24,'chargeable_or_unknown':3}}
    scope['binding']=canonical(scope)
    if path.is_file():
        old=read(path)
        if old!=scope:raise ValueError('Fresh task source or manifest changed; existing budgets were preserved')
    else:atomic_json(path,scope)
    return scope


class FreshAdmission:
    """Native run recovery interface; caller holds autonomous.lock."""
    def __init__(self,workspace,manifest_path):
        from autonomous_review import bootstrap
        from synthesis_pipeline import units
        self.workspace=Path(workspace).resolve()
        scope=prepare_scope(self.workspace,manifest_path);pointer=self.workspace/'autonomous_active.json'
        if pointer.is_file():
            self.run=(self.workspace/read(pointer)['run_directory']).resolve()
            if not self.run.is_relative_to(self.workspace):raise ValueError('Fresh run escaped workspace')
            self.path=self.run/'autonomous_state.json';self.state=read(self.path)
            if not self.state.get('fresh_review_scope'):
                # Recover only an untouched interrupted first bootstrap, never
                # reclassify an old scientific run as a new zero-budget task.
                if (self.state.get('calls') or self.state.get('requests_attempted')
                    or any(t.get('visits') or t.get('status')!='pending' for t in self.state.get('tasks',{}).values())):
                    raise ValueError('Existing non-fresh task cannot obtain fresh admission')
                self._initialize(scope)
        else:
            self.run,self.state=bootstrap(self.workspace,1,new_run=False)
            self.path=self.run/'autonomous_state.json';self._initialize(scope)
        validate_scope(self.state,self.path)
        inventory={u['id'] for u in units((self.run/'review_en.tex').read_text(encoding='utf-8'))}
        if inventory!=set(self.state['tasks']) or inventory!=set(self.state['strict_resume_budget']['units']):
            raise ValueError('Fresh native unit inventory changed')

    def _initialize(self,scope):
        import shutil
        started=self.state['started']
        self.state['fresh_review_scope']={'directory':str(self.workspace),'binding':scope['binding'],
            'manifest_path':scope['manifest_path'],'transport_root':str(self.workspace/'physical_requests')}
        self.state['strict_resume_budget']={'units':{key:{'writer':0,'reviewer':0} for key in self.state['tasks']},'reservations':[]}
        self.state['active_execution_lease']={'manifest_sha256':scope['binding'],'started_epoch':started,
            'window_mode':'until_complete','deadline_epoch':None,'work_deadline_epoch':None}
        self.state['execution_lease_history']=[dict(self.state['active_execution_lease'])]
        self.state['work_deadline']=self.state['deadline']
        shutil.copyfile(self.workspace/'scientific_revision_policy.json',self.run/'scientific_revision_policy.json')
        atomic_json(self.path,self.state)

    def pending_key(self):
        for key,task in self.state['tasks'].items():
            record=self.run/'synthesis_candidates'/(key+'.json')
            if task.get('in_flight') and task.get('status') in ('running','pending','retry'):
                # A terminated worker resumes the original visit. Its exact
                # request envelope/response, not a new visit, decides dispatch.
                return key
            if task.get('status') not in ('completed','blocked_budget','blocked_protocol','blocked_revision','blocked_no_increment') and record.is_file() and read(record).get('status')=='review_pending':return key
        return None

    def take_pending(self,key):
        record=self.run/'synthesis_candidates'/(key+'.json');source=record.with_suffix('.tex')
        if not record.is_file() or not source.is_file() or read(record).get('status')!='review_pending':return None
        text=source.read_text(encoding='utf-8');row=read(record)
        if row.get('candidate_sha256') and row['candidate_sha256']!=hashlib.sha256(text.encode()).hexdigest():raise ValueError('Pending candidate changed')
        return text

    def science_current(self):
        """A delivery retry does not buy another whole-manuscript review."""
        assembly=self.run/'reports/assembly.json'
        if not assembly.is_file():return False
        try:
            from fresh_delivery import validate_science
            validate_science(self.run,self.state,read(assembly))
            return True
        except (ValueError,OSError,KeyError,TypeError):return False


def validate_scope(state,path,transport_root=None):
    cap=state.get('fresh_review_scope')
    if not cap:raise ValueError('Missing fresh review admission')
    ws=Path(cap['directory']).resolve();scope=prepare_scope(ws,cap['manifest_path'])
    if scope['binding']!=cap['binding']:raise ValueError('Fresh admission binding changed')
    pointer=(ws/read(ws/'autonomous_active.json')['run_directory']).resolve()
    if Path(path).resolve()!=pointer/'autonomous_state.json':raise ValueError('Fresh native state path changed')
    # Native bootstrap deliberately normalizes Windows line endings once.
    # The original file bytes remain bound separately by source_files.
    if (pointer/'review_en.tex').read_text(encoding='utf-8')!=(ws/'review_en.tex').read_text(encoding='utf-8'):
        raise ValueError('Fresh original source changed')
    if transport_root is not None and Path(transport_root).resolve()!=Path(cap['transport_root']).resolve():raise ValueError('Fresh transport journal changed')
    return scope


def request_key(state,system,payload,role):
    return canonical({'scope':state['fresh_review_scope']['binding'],'unit':state.get('active_unit'),
                      'phase':state.get('phase'),'system':system,'payload':payload,'role':role})


def begin_request(state,path,system,payload,role):
    validate_scope(state,path)
    key=request_key(state,system,payload,role);root=Path(path).parent/'fresh_requests';root.mkdir(exist_ok=True)
    record=root/(key+'.json')
    if record.is_file():
        old=read(record)
        if old.get('key')!=key:raise ValueError('Fresh request binding changed')
        if old.get('status')=='RETURNED':
            response=root/(key+'.txt')
            if not response.is_file() or sha(response)!=old.get('response_sha256'):raise ValueError('Fresh returned response changed')
            return response.read_text(encoding='utf-8'),old.get('finish_reason')
        if old.get('status')!='NO_HTTP_DISPATCH':raise ValueError('Fresh request has unresolved transport; retained original allowance requires diagnosis')
        if time.time()<old.get('retry_not_before_epoch',0):raise ValueError('Fresh provider cooldown has not elapsed')
    envelope={'key':key,'status':'PENDING','phase':state.get('phase'),'unit':state.get('active_unit'),
              'role':role,'system':system,'payload':payload,'created_epoch':time.time()}
    atomic_json(record,envelope)
    state['fresh_active_request']={'key':key,'record':str(record.relative_to(Path(path).parent))}
    atomic_json(path,state)
    return None


def save_response(state,path,text,finish_reason):
    active=state.get('fresh_active_request')
    if not active:return
    record=Path(path).parent/active['record'];old=read(record)
    response=record.with_suffix('.txt');response.write_bytes(text.encode('utf-8'))
    old.update(status='RETURNED',response_sha256=sha(response),finish_reason=finish_reason,returned_epoch=time.time())
    atomic_json(record,old)


def save_no_dispatch(state,path,error):
    from provider_errors import ProviderCooldown
    if not isinstance(error,ProviderCooldown) or error.dispatch_count!=0:return
    active=state.get('fresh_active_request')
    if not active:return
    record=Path(path).parent/active['record'];old=read(record)
    old.update(status='NO_HTTP_DISPATCH',retry_not_before_epoch=error.retry_not_before_epoch)
    atomic_json(record,old)

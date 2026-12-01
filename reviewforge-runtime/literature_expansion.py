"""Bounded bibliography discovery and honest evidence/citation coverage.

Discovery never edits a manuscript, bibliography, accepted study or model budget.
Registered metadata and title-based routing are candidates, not scientific support.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor,as_completed
import csv
from datetime import datetime,timezone
import hashlib,json,re
import threading,time,unicodedata
from pathlib import Path
import urllib.parse,urllib.request
import urllib.error
import html
from reviewforge import atomic_json
from manuscript_integrity import citekeys,bibkeys

THEMES={
 'dynamic_training':r'hybrid|dynamic|neural|kinetic|learning',
 'physiology_population':r'physiolog|population|heterogene|lifeline|cellular',
 'metabolic_flux':r'flux balance|genome.scale|metabolic|stoichiometr',
 'observability_soft_sensors':r'observ|identifiab|soft.sensor|state estimation|monitor',
 'uncertainty_design':r'uncertain|gaussian|experiment.*design|active.learn|bayesian',
 'scale_transfer':r'scale.up|scale.down|transfer|multiscale|mass.transfer|gradient',
 'online_control':r'control|on.line|online|optimiza|optimisa|real.time'}

def normalize(doi):
    value=re.sub(r'^https?://(?:dx\.)?doi\.org/','',str(doi or '').strip(),flags=re.I).lower()
    return value if re.fullmatch(r'10\.\d{4,9}/\S+',value) else ''

def read(path,default):
    return json.loads(Path(path).read_text(encoding='utf-8')) if Path(path).is_file() else default

def fetch_crossref(doi):
    url='https://api.crossref.org/works/'+urllib.parse.quote(doi,safe='/')
    request=urllib.request.Request(url,headers={'User-Agent':'ReviewForge/5.0 (bounded academic bibliography discovery)','Accept':'application/json'})
    with urllib.request.urlopen(request,timeout=25) as response:return json.load(response)['message']

def expand(workspace,seed_dois,max_records=180,fetch=None):
    """One reference-chaining hop; cache exact registry responses across resumes."""
    if not 1<=max_records<=500:raise ValueError('Bound reference discovery to 1..500 records')
    root=Path(workspace);root.mkdir(parents=True,exist_ok=True);cache=root/'metadata_cache';cache.mkdir(exist_ok=True)
    fetch=fetch or fetch_crossref;known=read(root/'literature.json',[])
    existing={normalize(row.get('doi')) for row in known if isinstance(row,dict)}
    seeds=list(dict.fromkeys(normalize(d) for d in seed_dois if normalize(d)))[:max_records]
    records={};errors=[];parents={};cached=0;retrieved=0
    wait_file=root/'metadata_wait.json';network_lock=threading.Lock();last_send=[0.0]
    def get(doi):
        path=cache/(hashlib.sha256(doi.encode()).hexdigest()+'.json')
        saved=read(path,None)
        if saved is not None:
            message=saved['message']
            if saved.get('doi')!=doi or normalize(message.get('DOI'))!=doi:raise ValueError('Metadata cache identity changed')
            return doi,message,True
        # Registry HTTP limits are distinct from all model-account quotas. A
        # 429 stops queued discovery sends and is persisted across invocations.
        with network_lock:
            wait=read(wait_file,{})
            if time.time()<wait.get('retry_not_before_epoch',0):raise RuntimeError('Registry cooldown; uncached candidate deferred')
            if fetch is fetch_crossref:
                delay=.55-(time.monotonic()-last_send[0])
                if delay>0:time.sleep(delay)
            last_send[0]=time.monotonic()
            try:message=fetch(doi)
            except urllib.error.HTTPError as exc:
                if exc.code==429:
                    try:seconds=max(60,float(exc.headers.get('Retry-After','600')))
                    except (TypeError,ValueError):seconds=600
                    atomic_json(wait_file,{'status':'REGISTRY_RATE_LIMIT','retry_not_before_epoch':time.time()+seconds,'http_status':429})
                raise
        if normalize(message.get('DOI'))!=doi or not message.get('title'):raise ValueError('Registry DOI/title identity mismatch')
        atomic_json(path,{'doi':doi,'retrieved_utc':datetime.now(timezone.utc).isoformat(),'url':'https://api.crossref.org/works/'+urllib.parse.quote(doi,safe='/'),'message':message})
        return doi,message,False
    def gather(dois):
        nonlocal cached,retrieved
        with ThreadPoolExecutor(max_workers=min(2,len(dois) or 1)) as pool:
            futures={pool.submit(get,d):d for d in dois}
            for future in as_completed(futures):
                doi=futures[future]
                try:
                    _,message,reused=future.result();records[doi]=message
                    cached+=int(reused);retrieved+=int(not reused)
                except Exception as exc:errors.append({'doi':doi,'error':type(exc).__name__,'message':str(exc)[:180]})
    gather(seeds)
    for doi in seeds:
        for reference in records.get(doi,{}).get('reference',[]):
            child=normalize(reference.get('DOI'))
            if child and child not in seeds:parents.setdefault(child,[]).append(doi)
    gather(list(parents)[:max(0,max_records-len(records))])
    previous={row['doi']:row for row in read(root/'literature_candidates.json',[]) if isinstance(row,dict) and normalize(row.get('doi'))}
    bank=[]
    for doi,message in sorted(records.items()):
        title=re.sub(r'\s+',' ',html.unescape(re.sub(r'<[^>]*>','',message['title'][0]))).strip();authors=[(' '.join([a.get('given',''),a.get('family','')])).strip() for a in message.get('author',[])]
        date=next((message[k]['date-parts'][0] for k in ('published-print','published','published-online','issued') if message.get(k,{}).get('date-parts')),[])
        family=(message.get('author') or [{}])[0].get('family','Ref');year=date[0] if date else None
        bank.append({'key':re.sub(r'\W+','',family)+str(year or 'unknown')+hashlib.sha256(doi.encode()).hexdigest()[:6],
            'doi':doi,'title':title,'authors':authors,'year':year,'venue':(message.get('container-title') or [''])[0],
            'url':message.get('URL','https://doi.org/'+doi),'metadata_status':'REGISTERED_METADATA',
            'evidence_status':'NOT_PRIMARY_TEXT_VERIFIED','already_in_manuscript_catalogue':doi in existing,
            'discovered_from':sorted(parents.get(doi,[])),'seed':doi in seeds,
            'preliminary_title_themes':[name for name,pattern in THEMES.items() if re.search(pattern,title,re.I)],
            'scope_review_required':True,'abstract_available':bool(message.get('abstract')),
            'published_online':message.get('published-online',{}).get('date-parts'),
            'published_print':message.get('published-print',{}).get('date-parts'),
            'publisher_links':message.get('link',[]),'license':message.get('license',[]),
            'metadata_cache':'metadata_cache/'+hashlib.sha256(doi.encode()).hexdigest()+'.json'})
    previous.update({row['doi']:row for row in bank});bank=[previous[key] for key in sorted(previous)]
    atomic_json(root/'literature_candidates.json',bank)
    with (root/'literature_candidates.csv').open('w',encoding='utf-8-sig',newline='') as stream:
        fields=['doi','year','title','venue','already_in_manuscript_catalogue','preliminary_title_themes','evidence_status','url']
        writer=csv.DictWriter(stream,fieldnames=fields,extrasaction='ignore');writer.writeheader();writer.writerows(bank)
    report={'status':'CANDIDATE_BANK_ONLY','registered_candidates':len(bank),'additional_registered_candidates':sum(not r['already_in_manuscript_catalogue'] for r in bank),
        'verified_primary_claims_added':0,'metadata_network_calls':retrieved,'metadata_cache_reuses':cached,'errors':errors,
        'manuscript_or_bibliography_modified':False,'api_model_calls':0,
        'next':'Screen direct fermentation vs adjacent methods; read located primary evidence before integrating relevant comparisons. Counts alone never establish review coverage.'}
    atomic_json(root/'discovery_report.json',report)
    return report

def coverage(workspace,target=60,tex=None):
    """Report actual citations and inspectable anchors, without scientific approval."""
    if type(target) is not int or target<1:raise ValueError('Positive reference planning target required')
    root=Path(workspace);tex=tex if tex is not None else (root/'review_en.tex').read_text(encoding='utf-8')
    cited=set(citekeys(tex));bibliography=set(re.findall(r'\\bibitem(?:\[[^\]]*\])?\{([^{}]+)\}',tex))
    if (root/'references.bib').is_file():bibliography|=set(bibkeys((root/'references.bib').read_text(encoding='utf-8')))
    ledger=read(root/'evidence_ledger.json',[]);ledger=ledger.get('entries',[]) if isinstance(ledger,dict) else ledger
    located=set()
    for row in ledger:
        if not isinstance(row,dict):continue
        path=row.get('source_file');quote=row.get('supporting_excerpt',row.get('excerpt'));key=row.get('citekey')
        if not path and isinstance(row.get('source_directory'),str):path=row['source_directory']+'/source.txt'
        if row.get('source_type') in ('abstract','abstract_only','metadata_only'):continue
        if not isinstance(path,str) or not isinstance(quote,str) or len(quote.strip())<20 or not row.get('evidence_location',row.get('locator')):continue
        source=(root/path).resolve()
        if source.is_relative_to(root.resolve()) and source.is_file():
            normalize_text=lambda text:re.sub(r'\s+',' ',unicodedata.normalize('NFKC',text)).strip()
            if normalize_text(quote) in normalize_text(source.read_text(encoding='utf-8',errors='replace')):located.add(key)
    missing=sorted(cited-located);count=len(cited)
    return {'planning_reference_target':target,'actually_cited':count,'bibliography_entries':len(bibliography),
        'uncited_bibliography_entries':len(bibliography-cited),'citation_shortfall':max(0,target-count),
        'cited_with_located_evidence':len(cited&located),'cited_without_located_evidence':missing,
        'ready_for_requested_coverage':count>=target and not missing,'scientific_approval':False,
        'scope':'Located excerpts use NFKC and whitespace normalization, not entailment review. Use existing scientific gates; no new review round is created.'}

def configured_discovery(workspace):
    root=Path(workspace);policy=read(root/'literature_discovery.json',None)
    if policy is None:return {'status':'NOT_CONFIGURED','api_model_calls':0}
    if not isinstance(policy,dict) or not isinstance(policy.get('seed_dois'),list) or not policy['seed_dois']:
        raise ValueError('Configure a scoped list of review/primary seed DOIs for reference chaining')
    return expand(root,policy['seed_dois'],policy.get('max_records',180))

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('workspace');parser.add_argument('--seed',action='append',default=[]);parser.add_argument('--max-records',type=int,default=180);parser.add_argument('--coverage',action='store_true');parser.add_argument('--target',type=int,default=60)
    args=parser.parse_args();result=coverage(args.workspace,args.target) if args.coverage else expand(args.workspace,args.seed,args.max_records)
    print(json.dumps(result,ensure_ascii=False))

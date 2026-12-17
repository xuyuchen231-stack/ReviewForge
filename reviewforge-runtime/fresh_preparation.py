"""Prepare a genuine, UNACCEPTED source workspace for a new topic review.

Discovery and local imports are cached before any writing request. Bibliographic
counts are intake coverage, never scientific acceptance. Originals remain local.
"""
import hashlib
import html
import json
import re
import shutil
import time
import urllib.error
import urllib.parse
import xml.etree.ElementTree as ET
from pathlib import Path

from reviewforge import atomic_json

POLICY='fresh-source-preparation-v1'
# Legacy SICI suffixes include an article identifier in angle brackets.
# Keep those delimiters without consuming HTML tags on ordinary DOI links.
DOI=re.compile(r'10\.\d{4,9}/(?:\(sici\)[^\s<>"{}]+'
               r'(?:<|%3c|&lt;)[^\s<>"{}]+?(?:>|%3e|&gt;)[^\s<>"{}]+'
               r'|(?!\(sici\))[^\s<>"{}]+)', re.I)
SUPPORTED={'.pdf','.bib','.ris','.json','.txt','.md','.tex','.docx'}


def digest(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def identity(doi):
    value = re.sub(r'^https?://(?:dx\.)?doi\.org/','',str(doi).strip(),flags=re.I).rstrip('.,;').lower()
    if '/(sici)' in value:
        value = value.replace('%3c','<').replace('%3e','>').replace('&lt;','<').replace('&gt;','>')
    return value
def load(path):return json.loads(Path(path).read_text(encoding='utf-8'))
def escape(value):
    return ''.join({'\\':r'\textbackslash{}','{':r'\{','}':r'\}','$':r'\$','&':r'\&',
                    '%':r'\%','#':r'\#','_':r'\_','~':r'\textasciitilde{}','^':r'\textasciicircum{}'}.get(c,c) for c in str(value))


def input_files(paths):
    result=[]
    for given in paths:
        path=Path(given).resolve()
        if not path.exists():raise ValueError('Literature/manuscript input is missing: '+str(path))
        files=sorted(path.rglob('*')) if path.is_dir() else [path]
        for item in files:
            if (item.is_file() and not item.is_symlink() and item.suffix.lower() in SUPPORTED
                    and not any(part in {'.git','.venv','__pycache__'} for part in item.parts)):
                result.append(item)
    return sorted(set(result))


def text_document(path):
    path=Path(path);suffix=path.suffix.lower()
    if suffix=='.pdf':
        import fitz
        with fitz.open(path) as doc:pages=[p.get_text() for p in doc]
        return '\n\n'.join(pages),pages
    if suffix=='.docx':
        import zipfile
        with zipfile.ZipFile(path) as z:root=ET.fromstring(z.read('word/document.xml'))
        paragraphs=[''.join(p.itertext()) for p in root.iter('{http://schemas.openxmlformats.org/wordprocessingml/2006/main}p')]
        return '\n\n'.join(paragraphs),None
    return path.read_text(encoding='utf-8-sig'),None


class ResearchClient:
    """Public Crossref metadata and Europe PMC OA XML; no model-provider key."""
    def __init__(self,cache,fetch=None):
        from primary_text import download
        self.cache=Path(cache);self.cache.mkdir(parents=True,exist_ok=True)
        self.fetch=fetch or download
    def get(self,url,kind='json'):
        from research_wait import ResearchCooldown
        key=hashlib.sha256(url.encode()).hexdigest();path=self.cache/(key+'.json')
        if path.exists():
            record=load(path)
            if record.get('url')!=url:raise ValueError('Research cache identity changed')
            if record.get('retry_not_before_epoch',0)>time.time():
                raise ResearchCooldown(record['retry_not_before_epoch'])
            if 'payload' in record:return record['payload']
        try:
            raw=self.fetch(url)
            payload=json.loads(raw) if kind=='json' else raw.decode('utf-8')
        except urllib.error.HTTPError as exc:
            if exc.code in (429,503):
                try:delay=max(60,min(86400,int(exc.headers.get('Retry-After','300'))))
                except ValueError:delay=300
                retry=time.time()+delay
                atomic_json(path,{'url':url,'status':'COOLDOWN','retry_not_before_epoch':retry})
                raise ResearchCooldown(retry) from exc
            raise
        atomic_json(path,{'url':url,'retrieved_epoch':time.time(),'payload':payload})
        return payload
    @staticmethod
    def row(message):
        dates=message.get('published',message.get('issued',{})).get('date-parts',[[]])[0]
        return {'doi':identity(message.get('DOI','')),'title':html.unescape(' '.join(message.get('title',[]))),
            'authors':[' '.join(filter(None,[a.get('given'),a.get('family')])) for a in message.get('author',[])],
            'year':dates[0] if dates else None,'venue':' '.join(message.get('container-title',[])),
            'url':message.get('URL',''),'abstract':html.unescape(re.sub('<[^>]*>',' ',message.get('abstract',''))),
            'metadata_provider':'Crossref','metadata_verified':True}
    def lookup(self,doi):
        message=self.get('https://api.crossref.org/works/'+urllib.parse.quote(identity(doi),safe=''))['message']
        if identity(message.get('DOI'))!=identity(doi):raise ValueError('Crossref DOI identity mismatch')
        return self.row(message)
    def search(self,topic,limit):
        query=urllib.parse.urlencode({'query.bibliographic':topic,'rows':min(1000,limit)})
        return [self.row(row) for row in self.get('https://api.crossref.org/works?'+query)['message']['items']]
    def fulltext(self,row):
        doi=row.get('doi')
        if not doi:return None
        query=urllib.parse.urlencode({'query':'DOI:"'+doi+'"','format':'json','resultType':'core'})
        data=self.get('https://www.ebi.ac.uk/europepmc/webservices/rest/search?'+query)
        for item in data.get('resultList',{}).get('result',[]):
            if identity(item.get('doi',''))!=identity(doi) or item.get('isOpenAccess')!='Y':continue
            pmcid=item.get('pmcid','')
            if not re.fullmatch(r'PMC\d+',pmcid):continue
            url='https://www.ebi.ac.uk/europepmc/webservices/rest/'+pmcid+'/fullTextXML'
            xml=self.get(url,'xml');root=ET.fromstring(xml)
            actual=[identity(x.text or '') for x in root.iter('article-id') if x.get('pub-id-type')=='doi']
            if identity(doi) not in actual:raise ValueError('OA full-text DOI identity mismatch')
            # Preserve the XML including mathematical markup and exact original
            # paragraph text; extraction is not a certified formula conversion.
            paragraphs=[''.join(x.itertext()).strip() for x in root.iter() if x.tag in {'article-title','title','p','table-wrap','disp-formula'}]
            text='\n\n'.join(x for x in paragraphs if x)
            if len(text)>=1000:return {'text':text,'xml':xml,'sections':paragraphs,'url':url,'kind':'xml'}
        return None


def _local_records(files,client,originals):
    records=[];documents=[]
    for path in files:
        dest=originals/(digest(path)[:16]+'_'+path.name)
        if not dest.exists():shutil.copyfile(path,dest)
        text,pages=text_document(path)
        suffix=path.suffix.lower()
        # Bib/RIS/record JSON and plain DOI lists are catalogue inputs. Text,
        # Markdown and TeX articles retain their full original scientific text
        # just as local PDF/DOCX sources do; never replace them with abstracts.
        doi_lines=[line.strip().rstrip('.,;') for line in text.splitlines() if line.strip()]
        identifier_list=bool(doi_lines) and all(DOI.fullmatch(re.sub(r'^https?://(?:dx\.)?doi\.org/','',line,flags=re.I)) for line in doi_lines)
        reference_tex=bool(re.match(r'\s*\\(?:begin\{thebibliography\}|bibitem\b)',text))
        reference_heading=bool(re.match(r'\s*(?:#{1,6}\s*)?(?:references|bibliography|参考文献)\s*[:：]?\s*(?:\r?\n|$)',text,re.I))
        document=(suffix in {'.pdf','.docx'} or suffix in {'.txt','.md','.tex'}
                  and not identifier_list and not reference_tex and not reference_heading and not re.match(r'\s*@(?:article|book|inproceedings)\s*\{',text,re.I))
        if document:
            # Restrict a document's own identifier to front matter. A DOI found
            # only in its bibliography does not identify the document itself.
            match=DOI.search(text[:1800]);own=identity(match.group()) if match else ''
            row=client.lookup(own) if own else {'doi':'','title':path.stem,'authors':[],
                'year':None,'source_id':'local:'+digest(path),'metadata_verified':False}
            if own:
                title_tokens=set(re.findall(r'[a-z]{4,}',row['title'].lower()))
                front=set(re.findall(r'[a-z]{4,}',text[:2500].lower()))
                if title_tokens and len(title_tokens&front)/len(title_tokens)<.6:
                    raise ValueError('Local PDF/document identity does not match front-matter DOI: '+path.name)
            records.append(row);documents.append((row,text,pages,path,dest))
        else:
            for doi in dict.fromkeys(identity(x.group()) for x in DOI.finditer(text)):
                records.append(client.lookup(doi))
            if path.suffix.lower()=='.json':
                data=json.loads(text);rows=data if isinstance(data,list) else data.get('entries',data.get('studies',[]))
                for item in rows:
                    if isinstance(item,dict) and item.get('doi'):
                        records.append(client.lookup(item['doi']))
    return records,documents


def _scaffold(topic,rows):
    modelling=bool(re.search(r'\b(?:model\w*|simulat\w*|hybrid|ferment\w*|bioprocess\w*)\b',str(topic),re.I))
    headings=(['Scope and research question','Model formulation and mechanistic assumptions',
        'Measurements and inference','Evidence from applications and comparative evaluation',
        'Process decisions and implementation','Open questions and model selection'] if modelling else
        ['Scope and organizing question','Mechanisms and explanatory frameworks','Methods and measurements',
         'Comparative evidence','Applications and translation','Open questions and research priorities'])
    buckets=[[] for _ in headings]
    terms=[('review','perspective','taxonomy','overview'),
           ('kinetic','mechanis','formulat','stoichiometr','metabolic','differential','rate closure'),
           ('sensor','spectrosc','observ','inference','measurement','monitor','state estim'),
           ('validat','benchmark','compar','experimental','predict','case study'),
           ('control','optim','scale-up','scale up','transfer','feed','application','clinical'),
           ('uncertain','identifiab','design of experiment','experiment design','selection','outlook','challenge','priorit')]
    for row in rows:
        title=row['title'].lower();abstract=row.get('abstract','').lower()
        scores=[sum(3*title.count(word)+abstract.count(word) for word in group) for group in terms]
        # This is transparent source assignment for native evidence planning,
        # not an inference that a title establishes a mechanism or a result.
        specificity={0:1,1:3,2:4,3:0,4:5,5:2}
        role=max(range(len(scores)),key=lambda k:(scores[k],specificity[k])) if any(scores) else 3
        buckets[role].append(row)
    header=r'''\documentclass[10pt,a4paper,twocolumn]{article}
\usepackage[top=18mm,bottom=18mm,left=13.5mm,right=13.5mm,columnsep=6mm]{geometry}
\usepackage{fontspec,amsmath,amssymb,graphicx,booktabs,array,microtype}
\setmainfont{TeX Gyre Termes}
\usepackage[numbers,sort&compress]{natbib}
\usepackage[hidelinks]{hyperref}
'''
    body=header+'\\title{'+escape(topic)+'}\n\\author{}\n\\date{}\n\\begin{document}\n\\maketitle\n'
    body+=r'\section*{Abstract}'+'\nUnaccepted planning scaffold: write the abstract only after the body has passed source-bound scientific review.\n\n'
    for heading,studies in zip(headings,buckets):
        body+='\\section{'+heading+'}\n'
        body+='Unaccepted source assignment for '+escape(topic)+'. Address '+escape(heading.lower())+' using the original evidence, not these assignment notes. '
        for row in studies:
            body+='Inspect '+escape(row['title'])+' \\cite{'+row['key']+'}. '
        body+='Compare relevant studies by actual mechanism, inputs, validation and decision; do not invent an experiment or rank incompatible metrics.\n\n'
    body+='\\bibliographystyle{unsrtnat}\n\\bibliography{references}\n\\end{document}\n'
    return body


def prepare(job,topic,literature_paths=(),manuscript_path=None,min_references=60,
            max_candidates=120,discover=True,client=None,search_plan=None):
    job=Path(job).resolve();job.mkdir(parents=True,exist_ok=True)
    if not str(topic).strip():raise ValueError('A nonempty review topic is required')
    if not 1<=min_references<=max_candidates<=500:raise ValueError('Invalid bounded research coverage')
    paths=list(literature_paths)+([manuscript_path] if manuscript_path else [])
    files=input_files(paths);ws=job/'workspace';ws.mkdir(exist_ok=True)
    if any(job==p or job.is_relative_to(p) for p in [Path(x).resolve() for x in paths] if p.is_dir()):
        raise ValueError('Place the output job outside an imported literature directory')
    manifest={'version':1,'policy':POLICY,'topic':str(topic).strip(),'inputs':{str(p):digest(p) for p in files},
              'min_references':min_references,'max_candidates':max_candidates,'discover':bool(discover)}
    if search_plan is not None:manifest['search_plan']=search_plan
    bound=job/'research_inputs.json';checkpoint=job/'research_checkpoint.json'
    if bound.exists():
        if load(bound)!=manifest:raise ValueError('Bound research input changed; preserve the existing job and its budgets')
        if checkpoint.exists() and load(checkpoint).get('status')=='PREPARED_UNACCEPTED':
            result=load(checkpoint)
            for name,sha in result['prepared_files'].items():
                if digest(ws/name)!=sha:raise ValueError('Prepared research source changed')
            return result
    else:atomic_json(bound,manifest)
    originals=job/'originals';originals.mkdir(exist_ok=True)
    client=client or ResearchClient(job/'research_cache')
    author=Path(manuscript_path).resolve() if manuscript_path else None
    records,documents=_local_records([p for p in files if p!=author],client,originals)
    if author:
        snapshot=originals/(digest(author)[:16]+'_'+author.name)
        if not snapshot.exists():shutil.copyfile(author,snapshot)
        draft,pages=text_document(author)
        (ws/'author_manuscript.txt').write_bytes(draft.encode('utf-8'))
        if pages:atomic_json(ws/'author_manuscript_pages.json',pages)
        atomic_json(ws/'author_manuscript_provenance.json',{'sha256':digest(author),
            'text_sha256':hashlib.sha256(draft.encode('utf-8')).hexdigest(),
            'original_path':str(snapshot),'role':'author_context_not_primary_evidence',
            'formula_conversion_verified':False})
        from review_search import identifiers
        for doi in identifiers(draft):
            records.append(client.lookup(doi))
    locally_assigned={identity(row.get('doi','')) or row.get('source_id') for row in records}
    search_report=None
    if discover:
        if isinstance(client, ResearchClient):
            from review_search import run_search, intake
            search_report,bank=run_search(job/'literature_search',client,str(topic),locally_assigned,
                                          search_plan,digest(author) if author else '')
            atomic_json(ws/'search_coverage.json',search_report)
            if search_report['status']=='waiting':
                from research_wait import ResearchCooldown
                raise ResearchCooldown(max(search_report['deferred_until'].values()))
            if search_report['status']=='failed':
                result={'status':'BLOCKED_SEARCH_COVERAGE','workspace':str(ws),
                        'search':search_report,'scientific_review_passed':False,
                        'manuscript_complete':False,'budgets_reset':False}
                atomic_json(checkpoint,result)
                return result
            records.extend(intake(bank,client,str(topic)))
        else:
            # Legacy injected adapters implement only the original catalogue interface.
            records+=client.search(str(topic),max_candidates)
    unique={}
    for row in records:
        key=identity(row.get('doi','')) or row.get('source_id')
        if key and row.get('title'):unique.setdefault(key,dict(row))
    topic_tokens=set(re.findall(r'[a-z]{4,}',str(topic).lower()))-{'review','models','model','modelling','modeling'}
    # Relevance is a screening aid recorded in the manifest, never a source
    # claim. Unrelated discovery hits cannot pad the citation requirement.
    ranked=[]
    for key,row in unique.items():
        hay=(row['title']+' '+row.get('abstract','')).lower()
        score=sum(t in hay for t in topic_tokens)
        row['topic_screen']={'matched_terms':sorted(t for t in topic_tokens if t in hay),'status':'candidate_not_scientifically_screened'}
        required_matches=min(2,len(topic_tokens))
        if key in locally_assigned or score>=required_matches:ranked.append((score,key,row))
    rows=[r for _,_,r in sorted(ranked,key=lambda x:(x[1] not in locally_assigned,-x[0],x[1]))[:max_candidates]]
    entries=[];sources=ws/'sources';sources.mkdir(exist_ok=True)
    for row in rows:
        source_id=identity(row.get('doi','')) or row['source_id']
        row['key']='s'+hashlib.sha256(source_id.encode()).hexdigest()[:16]
        folder=sources/row['key'];folder.mkdir(exist_ok=True)
        doc=next((d for d in documents if (identity(d[0].get('doi','')) or d[0].get('source_id'))==source_id),None)
        primary=None
        if doc:
            _,text,pages,original,snapshot=doc
            shutil.copyfile(snapshot,folder/('original'+original.suffix.lower()))
            (folder/'source.txt').write_text(text,encoding='utf-8')
            if pages:atomic_json(folder/'pages.json',pages)
            atomic_json(folder/'source.json',{'doi':row.get('doi',''),'kind':'local_document','original_sha256':digest(original),'source_id':source_id})
        else:
            primary=client.fulltext(row)
            if primary:
                (folder/'source.txt').write_text(primary['text'],encoding='utf-8')
                if primary.get('xml'):(folder/'original.xml').write_text(primary['xml'],encoding='utf-8')
                if primary.get('sections'):atomic_json(folder/'sections.json',[{'text':s} for s in primary['sections']])
                atomic_json(folder/'source.json',{'doi':row.get('doi',''),'kind':primary['kind'],'url':primary['url'],
                    'source_sha256':digest(folder/'source.txt'),'formula_conversion_verified':False})
            else:
                (folder/'abstract.txt').write_text(row.get('abstract',''),encoding='utf-8')
                atomic_json(folder/'source.json',{'doi':row.get('doi',''),'kind':'abstract_only','source_id':source_id})
        access='full_text_excerpt' if doc or primary else 'abstract_only'
        row['source_directory']='sources/'+row['key'];row['source_access']=access
        if doc or primary or row.get('abstract','').strip():
            entries.append({'citekey':row['key'],'doi':row.get('doi',''),'source_id':source_id,
                'source_directory':row['source_directory'],'source_type':access,'claim_anchor':row['title'],
                'excerpt':row.get('abstract',''),'access_limit':'Source extraction does not itself validate a scientific claim.'})
    usable={e['citekey'] for e in entries};rows=[r for r in rows if r['key'] in usable]
    atomic_json(ws/'literature.json',rows);atomic_json(ws/'evidence_ledger.json',{'entries':entries})
    result={'version':1,'status':'BLOCKED_EVIDENCE_COVERAGE','workspace':str(ws),'topic':str(topic),
        'distinct_source_candidates':len(rows),'required_references':min_references,
        'full_text_sources':sum(r['source_access']=='full_text_excerpt' for r in rows),
        'scientific_review_passed':False,'manuscript_complete':False,'paid_models':False,'budgets_reset':False,
        'blocker':'Insufficient relevant inspectable source candidates; metadata alone is not evidence.'}
    if search_report is not None:
        result['search']=search_report
        admitted={r['doi'] for r in rows if r.get('doi')}
        inspected={r['doi'] for r in unique.values() if r.get('key') and r.get('doi')}
        relevant={key for _,key,_ in ranked}
        def decision(key,item):
            if key in admitted:return 'source_for_review'
            if key in inspected:return 'no_inspectable_text'
            if key in relevant:return 'intake_cap'
            if key in unique:return 'topic_screen'
            return item['disposition'] if item['disposition']!='awaiting_screen' else 'metadata_lead'
        atomic_json(job/'literature_search'/'intake.json',
                    {k:decision(k,v) for k,v in bank.items()})
    if len(rows)>=min_references:
        (ws/'review_en.tex').write_text(_scaffold(topic,rows),encoding='utf-8')
        bib=[]
        for row in rows:
            fields={'title':row['title'],'author':' and '.join(row.get('authors',[])),'year':row.get('year',''),
                    'journal':row.get('venue',''),'doi':row.get('doi','')}
            bib.append('@article{'+row['key']+',\n'+',\n'.join(k+'={'+escape(v)+'}' for k,v in fields.items() if v)+'\n}')
        (ws/'references.bib').write_text('\n\n'.join(bib),encoding='utf-8')
        atomic_json(ws/'scientific_revision_policy.json',{'version':1,'mode':'fresh_source_bound_review',
            'required_references':min_references,'abstract_max_words':180,'abstract_paragraphs':1,
            'no_source_access_inference':True,'quality_not_established_by_counts':True})
        (ws/'review_topic.txt').write_text(str(topic),encoding='utf-8')
        result.update(status='PREPARED_UNACCEPTED',blocker=None)
        result['prepared_files']={str(p.relative_to(ws)).replace('\\','/'):digest(p) for p in ws.rglob('*') if p.is_file()}
    atomic_json(checkpoint,result)
    return result

"""Explicit publication requirements, separate from scientific acceptance.

Counts are deterministic structural checks; they never approve claims or figures.
"""
import json,re
from pathlib import Path
from manuscript_integrity import citekeys,MANUAL
from literature_expansion import normalize

DEFAULT={'minimum_cited':60,'abstract_paragraphs':1,'abstract_english_max_words':180,
    'maximum_numbered_equations':20,'two_column':True,
    'mathematical_notation':'latex','figure_minimum_font_pt':6.5,
    'preferred_figure_body_height_mm':95,'figure_size_policy':'Reflow at final size; no unreadable scaling.'}

def active(text):
    return re.sub(r'(?m)(?<!\\)%[^\r\n]*','',text)

def abstract_body(tex):
    tex=active(tex)
    environments=list(re.finditer(r'\\begin\{abstract\}(.*?)\\end\{abstract\}',tex,re.S))
    if environments:
        if len(environments)!=1:raise ValueError('Multiple abstract environments')
        return environments[0].group(1)
    heading=re.search(r'\\(?:section|subsection)\*?(?:\[[^\]]*\])?\{(?:Abstract|摘要)\}',tex,re.I)
    if not heading:raise ValueError('Abstract heading or environment missing')
    next_heading=re.search(r'\\(?:section|subsection|chapter)\*?(?:\[[^\]]*\])?\{',tex[heading.end():])
    if not next_heading:raise ValueError('Abstract has no following article section')
    return tex[heading.end():heading.end()+next_heading.start()]

def words(text):
    text=re.sub(r'\\(?:cite\w*|label|ref|eqref)(?:\[[^\]]*\])*\{[^{}]*\}','',text)
    text=re.sub(r'\$[^$]*\$','',text)
    text=re.sub(r'\\[A-Za-z]+\*?(?:\[[^\]]*\])?','',text)
    return re.findall(r"[A-Za-z]+(?:[-'][A-Za-z]+)*",text)


def numbered_equations(tex):
    """Count AMS display numbers, including individual align/gather rows.

    An aligned/split block inside equation still has a single number. Starred
    environments are excluded. Explicit notag/nonumber rows are not counted.
    This is a structural estimate, never a mathematical-correctness verdict.
    """
    count=0
    for match in re.finditer(r'\\begin\{(equation|align|alignat|flalign|gather|multline)\}(.*?)\\end\{\1\}',tex,re.S):
        environment,body=match.groups()
        if environment in ('equation','multline'):
            count+=int(not re.search(r'\\(?:notag|nonumber)\b',body))
        else:
            rows=re.split(r'\\\\(?:\[[^\]]*\])?',body)
            count+=sum(bool(row.strip()) and not re.search(r'\\(?:notag|nonumber)\b',row) for row in rows)
    return count

def audit(tex,requirements=None,literature=(),language='en'):
    policy=dict(DEFAULT,**(requirements or {}));failures=[];tex=active(tex)
    try:body=abstract_body(tex)
    except ValueError as exc:body='';failures.append('missing_or_ambiguous_abstract')
    paragraphs=[p for p in re.split(r'\n\s*\n|\\par\b',body) if re.search(r'[A-Za-z\u3400-\u9fff]',p)]
    count=len(words(body));expected=policy['abstract_paragraphs']
    if len(paragraphs)!=expected:failures.append('abstract_paragraph_count')
    if language=='en' and count>policy['abstract_english_max_words']:failures.append('abstract_maximum_words')
    scientific_text=tex.split(r'\begin{thebibliography}',1)[0]
    cited=citekeys(scientific_text)
    bibliography_keys=MANUAL.findall(tex)
    starts=len(re.findall(r'\\begin\{thebibliography\}',tex))
    ends=len(re.findall(r'\\end\{thebibliography\}',tex))
    missing_bibliography=sorted(cited-set(bibliography_keys)) if starts or bibliography_keys else []
    if (starts or ends or bibliography_keys) and (starts!=1 or ends!=1):failures.append('bibliography_environment')
    if missing_bibliography:failures.append('missing_cited_bibliography_entries')
    if len(bibliography_keys)!=len(set(bibliography_keys)):failures.append('duplicate_bibliography_entries')
    by_key={row['key']:row for row in literature if isinstance(row,dict) and row.get('key')}
    unknown=[];identities=set()
    for key in sorted(cited):
        doi=normalize(by_key.get(key,{}).get('doi'))
        if doi:identities.add(doi)
        else:unknown.append(key)
    if unknown:failures.append('unresolved_cited_identity')
    if len(identities)<policy['minimum_cited']:failures.append('minimum_cited_works')
    equations=numbered_equations(tex)
    if equations>policy['maximum_numbered_equations']:failures.append('maximum_numbered_equations')
    if policy['two_column'] and not re.search(r'\\documentclass\[[^\]]*\btwocolumn\b[^\]]*\]',tex):failures.append('two_column_source')
    return {'status':'PASS' if not failures else 'FAILED','failures':failures,'policy':policy,
        'abstract':{'paragraphs':len(paragraphs),'english_words':count,'single_paragraph_required':True},
        'references':{'cited_keys':len(cited),'distinct_cited_works':len(identities),'unresolved_keys':unknown,
            'bibliography_items':len(bibliography_keys),'missing_bibliography_keys':missing_bibliography},'numbered_equations':equations,
        'numbered_math_environments':len(re.findall(r'\\begin\{(?:equation|align|alignat|flalign|gather|multline)\}',tex)),
        'scientific_approval':False,'mathematical_correctness_verified':False,
        'figure_latex_and_final_size':'Require source/render evidence, not inferable from TeX counts.'}

def audit_workspace(directory,requirements_path=None):
    root=Path(directory);path=Path(requirements_path or root/'manuscript_requirements.json')
    policy=json.loads(path.read_text(encoding='utf-8')) if path.is_file() else DEFAULT
    literature_path=root/'literature.json';literature=json.loads(literature_path.read_text(encoding='utf-8')) if literature_path.is_file() else []
    return {lang:audit((root/f'review_{lang}.tex').read_text(encoding='utf-8'),policy,literature,lang) for lang in ('en','zh') if (root/f'review_{lang}.tex').is_file()}

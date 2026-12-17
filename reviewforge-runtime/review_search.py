"""Bounded literature discovery shared by new reviews and existing-manuscript audits.

Only public topic terms and bibliographic identifiers enter the requests.
Retrieval, title screening and a matching DOI never certify a scientific claim.
"""
import argparse
import hashlib
import json
import re
import time
import urllib.parse
from collections import defaultdict
from pathlib import Path

from fresh_preparation import DOI, ResearchClient, digest, identity, load, text_document
from research_wait import ResearchCooldown
from reviewforge import atomic_json

VERSION = 1
AXES = ('broad', 'validation', 'counterevidence')
OA = 'https://api.openalex.org/works'
EPMC = 'https://www.ebi.ac.uk/europepmc/webservices/rest/search'


def doi_key(value):
    key = identity(value or '')
    while key.endswith(')') and key.count(')') > key.count('('):
        key = key[:-1]
    return key if DOI.fullmatch(key) else ''


def identifiers(text):
    return sorted({key for m in DOI.finditer(text) if (key := doi_key(m.group()))})


def search_plan(topic, options=None):
    """Freeze terms before looking at benchmark matches. Never search for benchmark DOIs."""
    topic = topic.strip()
    if not topic:
        raise ValueError('Search needs a public topic')
    options = dict(options or {})
    defaults = {
        'broad': [topic],
        'validation': [topic + ' independent validation comparative evaluation'],
        'counterevidence': [topic + ' limitations failure sensitivity bias'],
        'seeds': [], 'benchmarks': [], 'page_size': 50, 'pages': 1,
    }
    if re.search(r'\b(hybrid|grey.box|gray.box)\b', topic, re.I) and re.search(
            r'ferment|bioprocess|bioreactor', topic, re.I):
        defaults.update(
            broad=[topic, 'bioprocess semi-parametric modelling neural first principles',
                   'microbial fermentation gray-box grey-box soft sensor'],
            validation=['fermentation hybrid model independent validation batches'],
            counterevidence=['bioprocess model extrapolation uncertainty measurement bias'])
    if set(options) - set(defaults):
        raise ValueError('Unknown search plan field')
    plan = {**defaults, **options}
    for axis in AXES:
        terms = plan[axis]
        if (not isinstance(terms, list) or not 1 <= len(terms) <= 8 or
                not all(isinstance(s, str) and 0 < len(s.strip()) <= 500 for s in terms)):
            raise ValueError('Specify 1 to 8 public phrases per axis')
        plan[axis] = list(dict.fromkeys(' '.join(s.split()) for s in terms))
    for field, maximum in [('seeds', 6), ('benchmarks', 500)]:
        ids = plan[field]
        if not isinstance(ids, list) or len(ids) > maximum or any(
                not isinstance(x, str) or not doi_key(x) for x in ids):
            raise ValueError('Invalid DOI list for ' + field)
        plan[field] = sorted({doi_key(x) for x in ids})
    if any(d in ' '.join(plan[k]).lower() for k in AXES for d in plan['benchmarks']):
        raise ValueError('Do not put benchmark DOIs into discovery terms')
    if set(plan['seeds']) & set(plan['benchmarks']):
        raise ValueError('Citation seeds cannot double as withheld benchmarks')
    for field, maximum in [('pages', 3), ('page_size', 100)]:
        if type(plan[field]) is not int or not 1 <= plan[field] <= maximum:
            raise ValueError('Search limit exceeded for ' + field)
    return plan


def _convert(source, raw):
    if source == 'Crossref':
        row = ResearchClient.row(raw)
        row['type'] = raw.get('type', '')
    elif source == 'Europe PMC':
        row = dict(doi=raw.get('doi'), title=raw.get('title'), year=raw.get('pubYear'),
                   authors=[raw['authorString']] if raw.get('authorString') else [],
                   venue=raw.get('journalInfo', {}).get('journal', {}).get('title', ''),
                   abstract=raw.get('abstractText'), type=raw.get('pubType', ''),
                   accession=raw.get('id', ''))
    elif source == 'OpenAlex':
        row = dict(doi=raw.get('doi'), title=raw.get('title'), year=raw.get('publication_year'),
                   authors=[], type=raw.get('type'), accession=raw.get('id', ''))
    else:
        attrs = raw.get('attributes', {})
        row = dict(doi=raw.get('id'), title=next((item.get('title') for item in
                    attrs.get('titles', []) if item.get('title')), ''), authors=[],
                   year=attrs.get('publicationYear'), type=attrs.get('types', {}).get('resourceTypeGeneral'))
    row.update(doi=doi_key(row.get('doi')), title=(row.get('title') or '').strip(),
               abstract=row.get('abstract') or '', metadata_provider=source)
    return row


def _url(base, **params):
    return base + '?' + urllib.parse.urlencode(params)


def _pages(provider, phrase, n, page, cursor):
    if provider == 'Crossref':
        return _url('https://api.crossref.org/works', **{
            'query.bibliographic': phrase, 'rows': n, 'offset': (page-1)*n,
            'select': 'DOI,title,published,container-title,author,type,URL,abstract'})
    if provider == 'Europe PMC':
        return _url(EPMC, query=phrase, format='json', resultType='core',
                    pageSize=n, cursorMark=cursor)
    return _url('https://api.datacite.org/dois', query=phrase,
                **{'page[size]': n, 'page[number]': page})


def _extract(provider, data):
    if provider == 'Crossref':
        return data['message']['items'], data['message'].get('total-results')
    if provider == 'Europe PMC':
        return data['resultList'].get('result', []), data['hitCount']
    if provider == 'DataCite':
        return data['data'], data['meta'].get('total')
    return data['results'], data['meta']['count']


class Searches:
    def __init__(self, directory, client, plan):
        self.directory, self.client, self.plan = directory, client, plan
        self.queries, self.rows = [], {}
        self.failures = []
        self.size = plan['page_size']
        self.cooldowns = {}
        self.previous = {}
        self.skipped = set()

    def request(self, provider, axis, term, url, page=1, seed=''):
        key = hashlib.sha256(url.encode()).hexdigest()
        event = dict(provider=provider, axis=axis, term=term, page=page, seed=seed,
                     url=url, requested_epoch=time.time(), cache_key=key)
        old = self.previous.get(key)
        if old and old['status']=='ok':
            cache = self.client.cache / (key+'.json')
            if not cache.is_file() or digest(cache) != old['cache_sha256']:
                raise ValueError('Search cache changed. Preserve the original log.')
        if old and old['status']=='failed':
            self.queries.append(old)
            self.failures.append(key)
            return None
        self.queries.append(event)
        try:
            if self.cooldowns.get(provider, 0) > time.time() and not (
                    old and old['status']=='ok' and (self.client.cache/(key+'.json')).exists()):
                event.update(status='deferred', retry_not_before_epoch=self.cooldowns[provider])
                self.skipped.add(provider)
                return None
            data = self.client.get(url)
            cache = self.client.cache / (key+'.json')
            event.update(retrieved_epoch=load(cache)['retrieved_epoch'], cache_sha256=digest(cache))
            if axis == 'seed':
                if doi_key(data.get('doi')) != seed:
                    raise ValueError('Citation seed identity mismatch')
                event.update(status='ok', returned=1)
                return data
            raw, total = _extract(provider, data)
            rows = [_convert(provider, item) for item in raw]
            event.update(status='ok', returned=len(rows), total=total, hits=[])
            for idx, row in enumerate(rows, 1):
                self.record(row, event, idx)
            return data
        except ResearchCooldown as exc:
            event.update(status='cooldown', retry_not_before_epoch=exc.retry_not_before_epoch)
            self.cooldowns[provider] = exc.retry_not_before_epoch
            self.skipped.add(provider)
            return None
        except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError) as exc:
            event.update(status='failed', error=type(exc).__name__, http=getattr(exc, 'code', None))
            self.failures.append(key)
            return None
        finally:
            atomic_json(self.directory/'queries.json', self.queries)

    def record(self, row, event, rank):
        # Missing identifiers stay separate. Equal titles can reflect different reports.
        key = row['doi'] or event['cache_key'] + '-' + str(rank)
        event['hits'].append(key)
        item = self.rows.setdefault(key, dict(row, origins=[]))
        for name in ('abstract', 'authors', 'year', 'venue', 'title'):
            if row.get(name) and not item.get(name):
                item[name] = row[name]
        item['origins'].append(dict(axis=event['axis'], provider=event['provider'],
                                   seed=event['seed'], rank=rank, request=event['cache_key']))

    def discover(self):
        for axis in AXES:
            for phrase in self.plan[axis]:
                providers = ['Europe PMC'] if phrase.startswith('TITLE_ABS:') else ['Crossref', 'Europe PMC']
                if axis == 'validation' and 'Crossref' in providers:
                    providers.append('DataCite')
                for provider in providers:
                    cursor = '*'
                    for page in range(1, self.plan['pages']+1):
                        url = _pages(provider, phrase, self.size, page, cursor)
                        data = self.request(provider, axis, phrase, url, page)
                        if data is None and provider == 'Europe PMC' and self.queries[-1].get('status') == 'failed':
                            # A lightweight metadata response may still recover leads when a
                            # large core-response request timed out. Preserve the failed URL.
                            fallback = url.replace('resultType=core', 'resultType=lite')
                            data = self.request(provider, axis, phrase, fallback, page)
                            if (data is None and page == 1 and self.queries[-1]['status'] == 'failed'
                                    and re.fullmatch(r'[\w -]+', phrase)):
                                # A narrower title/abstract rescue is logged separately. It cannot
                                # establish coverage of the original full-text query.
                                narrowed = 'TITLE_ABS:('+' AND '.join(phrase.split())+')'
                                rescue = _pages(provider, narrowed, self.size, 1, '*')
                                self.request(provider, axis, narrowed,
                                             rescue.replace('resultType=core','resultType=lite'), 1)
                        if data is None:
                            break
                        event = self.queries[-1]
                        if event['returned'] < self.size or (event['total'] is not None
                                and int(event['total']) <= page*self.size):
                            break
                        if provider == 'Europe PMC':
                            nxt = data.get('nextCursorMark')
                            if not nxt or nxt == cursor:
                                break
                            cursor = nxt

    def trace(self, seed):
        url = _url(OA+'/https://doi.org/'+urllib.parse.quote(seed, safe='/'),
                   select='id,doi,referenced_works')
        work = self.request('OpenAlex', 'seed', seed, url, seed=seed)
        if not work:
            return
        wid = str(work.get('id', '')).split('/')[-1]
        if not re.fullmatch('W[0-9]+', wid):
            self.failures.append('unresolved seed '+seed)
            return
        refs = list(dict.fromkeys(str(x).split('/')[-1] for x in work.get('referenced_works', [])
                                  if re.fullmatch('W[0-9]+', str(x).split('/')[-1])))
        for axis in ('backward', 'forward'):
            for page in range(1, self.plan['pages']+1):
                chunk = refs[(page-1)*self.size:page*self.size]
                if axis == 'backward' and not chunk:
                    break
                query = ('openalex:'+'|'.join(chunk)) if axis == 'backward' else 'cites:'+wid
                url = _url(OA, filter=query, per_page=self.size,
                           page=1 if axis == 'backward' else page,
                           select='id,doi,title,publication_year,type')
                data = self.request('OpenAlex', axis, query, url, page, seed)
                if data is None:
                    break
                if axis == 'forward' and int(data['meta']['count']) <= page*self.size:
                    break
        self.queries[-1]['seed_references_available'] = len(refs)

    def finish(self, existing):
        titles = defaultdict(list)
        for key, row in self.rows.items():
            if row['title']:
                titles[re.sub(r'[\W_]', '', row['title'].casefold())].append(key)
        for key, row in self.rows.items():
            group = titles.get(re.sub(r'[\W_]', '', row['title'].casefold()), [])
            row['possible_versions'] = [other for other in group if other != key]
            row['in_input'] = key in existing
            row['disposition'] = ('already_referenced' if key in existing else
                                  'missing_doi' if not row['doi'] else
                                  'missing_title' if not row['title'] else
                                  'check_version' if row['possible_versions'] else
                                  'awaiting_screen')
        atomic_json(self.directory/'candidates.json', self.rows)
        observed = {key for key, row in self.rows.items() if row['doi']}
        checks = {}
        for label, ids in [('benchmarks', self.plan['benchmarks']), ('input', existing)]:
            checks[label] = dict(total=len(ids), matched=sorted(observed.intersection(ids)),
                                 unmatched=sorted(set(ids)-observed))
        successful = [q for q in self.queries if q['status'] == 'ok']
        missing = [axis for axis in AXES if not any(q['axis'] == axis for q in successful)]
        if not any(q['axis'] in ('backward','forward') for q in successful):
            missing.append('citation_tracing')
        status = 'failed' if missing else 'partial' if self.failures else 'retrieved'
        waiting = {k:v for k,v in self.cooldowns.items() if k in self.skipped}
        if waiting:
            status = 'waiting'
        report = dict(status=status, missing_axes=missing, failures=self.failures,
                      benchmark_check=('unconfigured' if not checks['benchmarks']['total'] else
                                       'misses' if checks['benchmarks']['unmatched'] else 'recovered'),
                      deferred_until=waiting,
                      queries=len(self.queries), records=sum(len(q.get('hits', [])) for q in successful),
                      distinct_dois=len(observed), rows_without_doi=len(self.rows)-len(observed),
                      coverage=checks, exhaustive=False, scientific_review_passed=False)
        atomic_json(self.directory/'report.json', report)
        return report


def run_search(directory, client, topic, existing=(), options=None, manuscript_hash=''):
    directory = Path(directory)
    directory.mkdir(exist_ok=True, parents=True)
    plan = search_plan(topic, options)
    existing = sorted({d for s in existing if (d := doi_key(s))})
    spec = dict(version=VERSION, topic=topic, plan=plan, existing=existing,
                manuscript_sha256=manuscript_hash)
    bound = directory/'plan.json'
    if bound.exists() and load(bound) != spec:
        raise ValueError('Search plan or input changed. Preserve this log and use another directory.')
    if not bound.exists():
        atomic_json(bound, spec)
    searches = Searches(directory, client, plan)
    history = directory/'attempts.json'
    if (directory/'queries.json').exists():
        old = load(history) if history.exists() else []
        last = load(directory/'queries.json')
        for event in [event for attempt in old for event in attempt] + last:
            searches.previous[event['cache_key']] = event
            if event.get('retry_not_before_epoch', 0) > time.time():
                searches.cooldowns[event['provider']] = event['retry_not_before_epoch']
        # Keep the failed request trail even if this pass stops mid-page.
        if any(x['status'] != 'ok' for x in last) and (not old or old[-1] != last):
            atomic_json(history, old+[last])
    searches.discover()
    seeds = plan['seeds'] or [k for k, v in searches.rows.items()
                             if v['doi'] and k not in plan['benchmarks']
                             and v['origins'][0]['axis'] == 'broad'][:2]
    for seed in seeds:
        searches.trace(seed)
    if not seeds:
        searches.failures.append('no traceable seed')
    return searches.finish(existing), searches.rows


def intake(rows, client=None, topic='', limit=15):
    """Retain metadata leads for screening. Never treat a repository item as an article."""
    terms = set(re.findall('[a-z]{4,}', topic.lower())) - {'model','models','modelling','modeling','review'}
    def score(item):
        return sum(t in item['title'].lower() for t in terms)
    for item in sorted(rows.values(), key=score, reverse=True):
        if item['disposition'] != 'awaiting_screen':
            continue
        if str(item.get('type','')).lower() in {'dataset','software','data set','posted-content','preprint'}:
            item['disposition'] = 'check_version_or_dataset'
            continue
        if not any(p['provider'] in ('Crossref', 'Europe PMC') for p in item['origins']):
            if (not client or not terms or score(item)<min(2,len(terms)) or limit <= 0
                    or not any(p['provider']=='OpenAlex' for p in item['origins'])):
                continue
            limit -= 1
            try:
                yield client.lookup(item['doi'])
            except (OSError, KeyError, ValueError):
                item['disposition'] = 'metadata_lookup_failed'
            continue
        yield {k:v for k,v in item.items() if k not in ('origins','in_input','possible_versions','disposition')}


def main():
    from autonomous_review import RunLock
    parser = argparse.ArgumentParser()
    parser.add_argument('--topic', required=True)
    parser.add_argument('--job-directory', required=True, type=Path)
    parser.add_argument('--manuscript-path', type=Path)
    parser.add_argument('--search-plan', type=Path)
    parser.add_argument('--literature-path', action='append', type=Path, default=[])
    args = parser.parse_args()
    from fresh_preparation import input_files
    inputs = input_files(args.literature_path + ([args.manuscript_path] if args.manuscript_path else []))
    if args.manuscript_path and (not args.manuscript_path.is_file() or args.manuscript_path.resolve() not in inputs):
        parser.error('Use a supported manuscript file')
    job = args.job_directory.resolve()/'literature_search'
    if any(p.is_dir() and job.is_relative_to(p.resolve()) for p in args.literature_path):
        parser.error('Choose an output outside the literature directory')
    job.mkdir(exist_ok=True, parents=True)
    with RunLock(job/'search.lock'):
        existing = {d for p in inputs for d in identifiers(text_document(p)[0])}
        options = json.loads(args.search_plan.read_text('utf-8-sig')) if args.search_plan else None
        client = ResearchClient(job/'cache')
        report, _ = run_search(job, client, args.topic, existing, options,
                               digest(args.manuscript_path) if args.manuscript_path else '')
        print(json.dumps({**report, 'directory':str(job)}, ensure_ascii=True))
        return 2 if report['status']=='waiting' else int(report['status']=='failed')


if __name__ == '__main__':
    raise SystemExit(main())

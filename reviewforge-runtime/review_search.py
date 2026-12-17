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
        if not options:
            options.update(titles=['dynamic flux balance microbial metabolism',
                                   'bioprocess identifiability parameter estimation',
                                   'fermentation soft sensor biomass estimation',
                                   'model predictive control fed batch fermentation',
                                   'scale down bioreactor mixing gradients'],
                           datasets=['fermentation process data', 'yeast cultivations',
                                     'bioreactor online measurements'])
    # Optional channels stay absent in older frozen plans.
    for field, limit in (('titles', 24), ('datasets', 8), ('rank_terms', 16)):
        if field not in options:
            continue
        terms = options[field]
        if (not isinstance(terms, list) or not 1 <= len(terms) <= limit or
                not all(isinstance(t, str) and 0 < len(t.strip()) <= 250 for t in terms)):
            raise ValueError('Invalid search terms for ' + field)
        options[field] = list(dict.fromkeys(' '.join(t.split()) for t in terms))
        defaults[field] = []
    if 'epmc_lite' in options:
        if type(options['epmc_lite']) is not bool:
            raise ValueError('epmc_lite must be a boolean')
        defaults['epmc_lite'] = False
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
    if any(d in ' '.join(plan[k]).lower() for k in (*AXES, 'titles', 'datasets', 'rank_terms') if k in plan
           for d in plan['benchmarks']):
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
        self.gaps = []
        self.truncated = []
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
            event.update(status='cooldown', retry_not_before_epoch=exc.retry_not_before_epoch,
                         http=getattr(exc.__cause__, 'code', None))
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
        if event['axis'] == 'rank_terms' and not item['origins']:
            item.pop('metadata_verified', None)
        elif row.get('metadata_verified'):
            item.update(metadata_verified=True, type=row.get('type',''))
        for name in ('abstract', 'authors', 'year', 'venue', 'title'):
            if row.get(name) and not item.get(name):
                item[name] = row[name]
        item['origins'].append(dict(axis=event['axis'], provider=event['provider'],
                                   seed=event['seed'], rank=rank, request=event['cache_key']))

    def _europe(self, axis, phrase):
        # A result window is a record budget, independent of HTTP payload size.
        # Carry the opaque cursor across small requests, including core -> lite.
        budget = self.size * self.plan['pages']
        step = min(self.size, 20)
        lite = self.plan.get('epmc_lite', False)
        cursor, seen, count = '*', set(), 0
        for page in range(1, (budget + step - 1)//step + 1):
            n = min(step, budget-count)
            url = _pages('Europe PMC', phrase, n, page, cursor)
            if lite:
                url = url.replace('resultType=core','resultType=lite')
            data = self.request('Europe PMC', axis, phrase, url, page)
            if not data and self.queries[-1]['status'] == 'failed' and not lite:
                lite = True
                data = self.request('Europe PMC', axis, phrase,
                                    url.replace('resultType=core','resultType=lite'), page)
            # A slow cursor can exhaust the gateway deadline even with a small response.
            # Change only the payload size, never the query, cursor, or record ceiling.
            if (not data and self.queries[-1]['status'] == 'failed'
                    and budget-count > n and self.queries[-1].get('error') in
                    ('TimeoutError', 'URLError', 'HTTPError')):
                failed = self.queries[-1]
                if failed.get('http') in (None, 408, 500, 502, 504):
                    window = _pages('Europe PMC', phrase, budget-count, page, cursor)
                    data = self.request('Europe PMC', axis, phrase,
                                        window.replace('resultType=core','resultType=lite'), page)
                    self.queries[-1]['resumes_failed_page'] = failed['cache_key']
            if not data:
                if (page == 1 and self.queries[-1]['status'] == 'failed'
                        and re.fullmatch(r'[\w -]+', phrase)):
                    narrowed = 'TITLE_ABS:('+' AND '.join(phrase.split())+')'
                    rescue = _pages('Europe PMC', narrowed, n, 1, '*')
                    self.request('Europe PMC', axis, narrowed,
                                 rescue.replace('resultType=core','resultType=lite'), 1)
                return
            event = self.queries[-1]
            count += event['returned']
            if count >= int(event['total']):
                return
            if count >= budget:
                self.truncated.append(event['cache_key'])
                return
            seen.add(cursor)
            cursor = data.get('nextCursorMark')
            if not cursor or cursor in seen or not event['returned']:
                self.gaps.append(event['cache_key'])
                return
        self.gaps.append(self.queries[-1]['cache_key'])

    def _supplementary(self):
        for phrase in self.plan.get('rank_terms', []):
            url = _url('https://api.crossref.org/works', **{
                'query.bibliographic':phrase, 'rows':1000, 'offset':0, 'select':'DOI,title'})
            if self.request('Crossref', 'rank_terms', phrase, url):
                event = self.queries[-1]
                if int(event['total'] or 0) > event['returned']:
                    self.truncated.append(event['cache_key'])
        for axis, provider in [('titles', 'Crossref'), ('datasets', 'DataCite')]:
            for phrase in self.plan.get(axis, []):
                for page in range(1, self.plan['pages']+1):
                    url = _pages(provider, phrase, self.size, page, '*')
                    if axis == 'titles':
                        url = url.replace('query.bibliographic=', 'query.title=')
                    if not self.request(provider, axis, phrase, url, page):
                        break
                    event = self.queries[-1]
                    if int(event['total'] or 0) <= page*self.size or event['returned'] < self.size:
                        break
                    if page == self.plan['pages']:
                        self.truncated.append(event['cache_key'])

    def discover(self):
        for axis in AXES:
            for phrase in self.plan[axis]:
                providers = ['Europe PMC'] if phrase.startswith('TITLE_ABS:') else ['Crossref', 'Europe PMC']
                if axis == 'validation' and 'Crossref' in providers:
                    providers.append('DataCite')
                for provider in providers:
                    if provider == 'Europe PMC':
                        self._europe(axis, phrase)
                        continue
                    for page in range(1, self.plan['pages']+1):
                        url = _pages(provider, phrase, self.size, page, '*')
                        if not self.request(provider, axis, phrase, url, page):
                            break
                        event = self.queries[-1]
                        if event['returned'] < self.size or (event['total'] is not None
                                and int(event['total']) <= page*self.size):
                            break
                        if page == self.plan['pages'] and event['total'] is not None:
                            self.truncated.append(event['cache_key'])
        self._supplementary()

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
                if page == self.plan['pages'] and (len(refs) if axis == 'backward'
                        else int(data['meta']['count'])) > page*self.size:
                    self.truncated.append(self.queries[-1]['cache_key'])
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
        status = 'failed' if missing else 'partial' if self.failures or self.gaps else 'retrieved'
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
        report['europe_pmc_windows'] = []
        for axis in AXES:
            for phrase in self.plan[axis]:
                pages = [q for q in successful if q['provider'] == 'Europe PMC'
                         and q['axis'] == axis and q['term'] == phrase]
                count = sum(q['returned'] for q in pages)
                available = int(pages[0]['total']) if pages else None
                requested = self.size * self.plan['pages']
                report['europe_pmc_windows'].append(dict(axis=axis, term=phrase,
                    requested=requested, available=available, returned=count,
                    complete=available is not None and count == min(requested, available)
                    and all(int(q['total']) == available for q in pages)))
        report['incomplete_paging'] = self.gaps
        report['bounded_windows'] = self.truncated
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
        if not any(p['provider'] in ('Crossref', 'Europe PMC') and p['axis'] != 'rank_terms'
                   for p in item['origins']):
            if (not client or not terms or score(item)<min(2,len(terms)) or limit <= 0
                    or not any(p['provider']=='OpenAlex' or p['axis']=='rank_terms' for p in item['origins'])):
                continue
            limit -= 1
            try:
                yield client.lookup(item['doi'])
            except (OSError, KeyError, ValueError):
                item['disposition'] = 'metadata_lookup_failed'
            continue
        yield {k:v for k,v in item.items() if k not in ('origins','in_input','possible_versions','disposition')}


def compare_search(baseline, current, rows):
    """Report incremental recovery on the original denominator, without known-item lookups."""
    baseline = Path(baseline).resolve()
    if baseline == Path(current).resolve():
        raise ValueError('Use a separate baseline search directory')
    prior = load(baseline/'plan.json')
    old_queries = load(baseline/'queries.json')
    report = load(baseline/'report.json')
    new = load(Path(current)/'plan.json')
    if report['status'] not in ('retrieved', 'partial') or prior['topic'] != new['topic']:
        raise ValueError('Use a completed search of the same topic')
    cohort = set(prior['existing'])
    if not cohort or not cohort.issubset(new['existing']):
        raise ValueError('The updated input must retain the baseline bibliography')
    observed = {k for q in old_queries if q.get('status') == 'ok' for k in q.get('hits', [])}
    before = cohort & observed
    check = report['coverage']['input']
    if before != set(check['matched']) or cohort-before != set(check['unmatched']):
        raise ValueError('Inconsistent baseline coverage')
    queries = load(Path(current)/'queries.json')
    lookup = {q['cache_key']: q for q in queries if q['status'] == 'ok'}
    seeds = {q['seed'] for q in queries if q['axis'] == 'seed'}
    routes, targeted, gaps = {}, [], []
    for doi in sorted(cohort-before):
        record = rows.get(doi)
        if not record:
            gaps.append(doi)
            continue
        routes[doi] = []
        for origin in record['origins']:
            q = lookup[origin['request']]
            if doi not in q['hits']:
                raise ValueError('Origin not found in actual search results')
            if doi in seeds or doi in urllib.parse.unquote(q['term']).lower():
                continue
            routes[doi].append({**origin, 'term':q['term'], 'page':q['page']})
        if not routes[doi]:
            routes.pop(doi)
            targeted.append(doi)
    delta = dict(total=len(cohort), baseline=len(before), cumulative=len(before)+len(routes),
                 newly_recovered=routes, targeted_only=targeted, still_missing=gaps,
                 baseline_only=sorted(before-rows.keys()),
                 baseline_log_sha256=digest(baseline/'queries.json'),
                 current_log_sha256=digest(Path(current)/'queries.json'),
                 exhaustive=False, scientific_review_passed=False)
    atomic_json(Path(current)/'comparison.json', delta)
    return delta


def main():
    from autonomous_review import RunLock
    parser = argparse.ArgumentParser()
    parser.add_argument('--topic', required=True)
    parser.add_argument('--job-directory', required=True, type=Path)
    parser.add_argument('--manuscript-path', type=Path)
    parser.add_argument('--search-plan', type=Path)
    parser.add_argument('--compare-search', type=Path)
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
        report, rows = run_search(job, client, args.topic, existing, options,
                               digest(args.manuscript_path) if args.manuscript_path else '')
        if args.compare_search and report['status'] in ('partial', 'retrieved'):
            compare_search(args.compare_search, job, rows)
        print(json.dumps({**report, 'directory':str(job)}, ensure_ascii=True))
        return 2 if report['status']=='waiting' else int(report['status']=='failed')


if __name__ == '__main__':
    raise SystemExit(main())

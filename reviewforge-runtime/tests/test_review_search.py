import json
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import fresh_preparation as fresh
import review_search as search


SEED = '10.1234/seed'
BENCH = '10.1234/benchmark'
PLAN = dict(broad=['public topic'], validation=['test runs'], counterevidence=['limitations'],
            seeds=[SEED], benchmarks=[BENCH], page_size=2, pages=2)


class CoverageTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        self.calls = []
        self.client = fresh.ResearchClient(self.path/'cache', self.fetch)
        self.block = False

    def fetch(self, url):
        self.calls.append(url)
        params = parse_qs(urlsplit(url).query)
        if 'openalex.org' in url and 'filter' not in params:
            data = dict(doi=SEED, id='https://openalex.org/W1',
                        referenced_works=['https://openalex.org/W2'])
        elif 'openalex.org' in url:
            key = BENCH if params['filter'][0].startswith('cites:') else '10.1234/early'
            data = dict(results=[dict(doi='https://doi.org/'+key, title=key)], meta=dict(count=1))
        elif 'crossref.org' in url:
            row = dict(DOI='10.1234/new', title=['Hybrid fermentation study'],
                       abstract='Hybrid fermentation data', published={'date-parts':[[2023]]})
            data = {'message':{'items':[row,dict(DOI='10.1234/item',title=['Hybrid fermentation preprint'])]
                    if params['offset']==['0'] else [dict(DOI='10.1234/extra',title=['Other topic'])],
                    'total-results':3}}
        elif 'datacite.org' in url:
            data = dict(data=[dict(id='10.1234/archive', attributes={'titles':[{'title':'Dataset'}]})],
                        meta=dict(total=1))
        elif 'ebi.ac.uk' in url:
            if self.block:
                raise urllib.error.HTTPError(url, 429, 'wait', {'Retry-After':'600'}, None)
            data = dict(hitCount=3, nextCursorMark='page2', resultList={'result':[
                dict(doi='10.1234/NEW', title='Hybrid fermentation study'),
                dict(id='5555',title='Unlinked paper')] if params['cursorMark']==['*']
                else [dict(doi='10.1234/version',title='Hybrid fermentation preprint')]})
        else:
            raise AssertionError(url)
        return json.dumps(data).encode()

    def run_plan(self, options=None):
        return search.run_search(self.path/'audit',self.client,'Hybrid fermentation',
                                 existing=['10.1234/early'],options=options or PLAN)

    def test_legacy_sici_dois_survive_source_text_and_provider_records(self):
        prefix = '10.1234/(sici)1097-0290(19970620)54:6'
        key = prefix + '<549::aid-bit6>3.0.co;2-j'
        for doi in (key, key.replace('<','%3C').replace('>','%3E'),
                    key.replace('<','&lt;').replace('>','&gt;')):
            self.assertEqual([key], search.identifiers(r'\url{https://doi.org/' + doi + '}.'))
            self.assertEqual(key, search._convert('Crossref', {'DOI': doi.upper()})['doi'])
        self.assertEqual([], search.identifiers(prefix))
        self.assertEqual(['10.1234/foo'], search.identifiers('<a>10.1234/foo</a>'))

    def test_europe_small_pages_retain_scope_until_record_limit(self):
        def fetch(url):
            if 'ebi.ac.uk' not in url:
                return self.fetch(url)
            self.calls.append(url)
            args = parse_qs(urlsplit(url).query)
            offset = {'*':0, 'next20':20, 'next40':40}[args['cursorMark'][0]]
            n = int(args['pageSize'][0])
            self.assertLessEqual(n,20)
            self.assertEqual('lite',args['resultType'][0])
            return json.dumps(dict(hitCount=77,nextCursorMark='next'+str(offset+n),
                resultList={'result':[dict(doi='10.1234/t'+str(i),title=str(i))
                                      for i in range(offset,offset+n)]})).encode()
        self.client.fetch = fetch
        opts = dict(PLAN, page_size=23, pages=2, epmc_lite=True)
        report,rows = self.run_plan(opts)
        self.assertEqual('retrieved',report['status'])
        self.assertIn('10.1234/t45',rows)
        self.assertNotIn('10.1234/t46',rows)
        self.assertTrue(report['bounded_windows'])
        calls = list(self.calls)
        self.assertEqual(self.run_plan(opts),(report,rows))
        self.assertEqual(calls,self.calls)

    def test_timeout_on_second_cursor_recovers_unread_tail_only(self):
        def fetch(url):
            if 'ebi.ac.uk' not in url:
                return self.fetch(url)
            self.calls.append(url)
            args = parse_qs(urlsplit(url).query)
            offset = 0 if args['cursorMark'] == ['*'] else 20
            size = int(args['pageSize'][0])
            if offset and size == 20:
                raise TimeoutError()
            if offset:
                self.assertEqual(size,130)
                self.assertEqual(args['cursorMark'],['a+b=='])
            return json.dumps(dict(hitCount=212,nextCursorMark='a+b==',
                resultList={'result':[dict(doi='10.1234/page'+str(i),title='title '+str(i))
                                    for i in range(offset,offset+size)]})).encode()
        self.client.fetch=fetch
        opts=dict(PLAN,page_size=75,pages=2,epmc_lite=True)
        report,rows=self.run_plan(opts)
        self.assertEqual(len(report['failures']),3)
        self.assertTrue(all(w['complete'] for w in report['europe_pmc_windows']))
        self.assertEqual(report['europe_pmc_windows'][0]['returned'],150)
        self.assertEqual(len(rows['10.1234/page20']['origins']),3)
        self.assertNotIn('10.1234/page150',rows)
        before = list(self.calls)
        self.assertEqual(self.run_plan(opts), (report,rows))
        self.assertEqual(before,self.calls)

    def test_repository_wait_never_starts_large_page_during_cooldown(self):
        self.block=True
        report,_=self.run_plan(dict(PLAN,page_size=75))
        self.assertEqual(report['status'],'waiting')
        self.assertEqual(sum('ebi.ac.uk' in u for u in self.calls),1)
        self.assertFalse(any(w['complete'] for w in report['europe_pmc_windows']))

    def test_stalled_cursor_is_not_completion(self):
        def fetch(url):
            if 'ebi.ac.uk' in url:
                return json.dumps(dict(hitCount=60,nextCursorMark='*',
                    resultList={'result':[dict(doi='10.1234/abc')]})).encode()
            return self.fetch(url)
        self.client.fetch=fetch
        report,_=self.run_plan()
        self.assertEqual(report['status'],'partial')
        self.assertEqual(len(report['incomplete_paging']),3)

    def test_comparison_separates_targeted_seeds_and_cross_run_recovery(self):
        first=self.path/'first'
        second=self.path/'second'
        ids=[SEED,'10.1234/archive','10.1234/new','10.1234/not-returned']
        def fetch(url):
            if 'datacite.org' in url:
                return json.dumps(dict(data=[],meta=dict(total=0))).encode()
            return self.fetch(url)
        old=fresh.ResearchClient(self.path/'prior-cache',fetch)
        search.run_search(first,old,'topic',ids,PLAN)
        opts=dict(PLAN,titles=['network constraints'],datasets=['yeast measurements'],
                  rank_terms=['mechanistic kinetics'])
        def with_seed(url):
            data=self.fetch(url)
            if 'query.title=' in url:
                payload=json.loads(data)
                payload['message']['items'][0].update(DOI=SEED)
                return json.dumps(payload).encode()
            return data
        self.client.fetch=with_seed
        _,rows=search.run_search(second,self.client,'topic',ids+['10.1234/extra'],opts)
        delta=search.compare_search(first,second,rows)
        self.assertEqual(delta['total'],4)
        self.assertEqual(delta['baseline'],1)
        self.assertEqual(delta['cumulative'],2)
        self.assertEqual(delta['targeted_only'],[SEED])
        self.assertEqual(delta['still_missing'],['10.1234/not-returned'])
        self.assertEqual(set(delta['newly_recovered']),{'10.1234/archive'})
        self.assertFalse(delta['scientific_review_passed'])
        self.assertTrue(any('query.title=' in url for url in self.calls))
        self.assertTrue(any('rows=1000' in url for url in self.calls))
        with self.assertRaises(ValueError):
            search.compare_search(second,first,rows)

    def test_optional_filters_cannot_disclose_held_out_dois(self):
        for key in ('titles','datasets','rank_terms'):
            for values in ([BENCH], [''],['x']*25):
                with self.assertRaises(ValueError):
                    search.search_plan('topic',dict(PLAN,**{key:values}))
        with self.assertRaises(ValueError):
            search.search_plan('topic',dict(epmc_lite='true'))

    def test_default_topic_search_adds_mechanisms_and_repository_aliases(self):
        plan=search.search_plan('Hybrid models of fermentation')
        self.assertTrue(plan['datasets'] and plan['titles'])
        self.assertEqual(plan,search.search_plan('Hybrid models of fermentation',plan))
        self.assertNotIn('datasets',search.search_plan('Hybrid models of fermentation',PLAN))

    def test_compact_rank_record_alone_does_not_prove_a_claim(self):
        item=dict(doi='10.1234/test',title='Hybrid fermentation',disposition='awaiting_screen',
                  origins=[dict(provider='Crossref',axis='rank_terms')])
        self.assertEqual([],list(search.intake({'a':item})))

    def test_real_paths_dedup_and_benchmark_separation(self):
        report, rows = self.run_plan()
        self.assertEqual(report['status'],'retrieved')
        self.assertEqual(report['coverage']['benchmarks']['matched'],[BENCH])
        self.assertFalse(any('benchmark' in url for url in self.calls))
        self.assertEqual(rows['10.1234/early']['disposition'],'already_referenced')
        self.assertEqual(len(rows['10.1234/new']['origins']),6)
        self.assertEqual(rows['10.1234/item']['possible_versions'],['10.1234/version'])
        self.assertEqual(report['rows_without_doi'],3)
        self.assertFalse(report['scientific_review_passed'])
        self.assertFalse(report['exhaustive'])
        self.assertIn('10.1234/extra',rows)
        self.assertEqual(set(p['axis'] for p in rows['10.1234/new']['origins']),set(search.AXES))
        self.assertNotIn('10.1234/archive',[r['doi'] for r in search.intake(rows)])
        self.assertTrue(any('cursorMark=page2' in u for u in self.calls))
        before=list(self.calls)
        self.assertEqual(self.run_plan(),(report,rows))
        self.assertEqual(before,self.calls)
        with self.assertRaisesRegex(ValueError,'plan or input'):
            self.run_plan(dict(PLAN,pages=1))

    def test_provider_wait_and_resume(self):
        self.block=True
        report,_=self.run_plan()
        self.assertEqual(report['status'],'waiting')
        self.assertEqual(sum('ebi.ac.uk' in url for url in self.calls),1)
        self.assertTrue(any('openalex.org' in u for u in self.calls))
        before=len(self.calls)
        self.run_plan()
        self.assertEqual(len(self.calls),before)
        self.block=False
        with patch('time.time',return_value=report['deferred_until']['Europe PMC']+1):
            report,_=self.run_plan()
        self.assertEqual(report['status'],'retrieved')
        self.assertTrue(all('ebi.ac.uk' in u for u in self.calls[before:]))

    def test_failures_are_not_silent_negatives(self):
        def fetch(url):
            if 'crossref.org' in url:
                raise TimeoutError()
            return self.fetch(url)
        self.client.fetch=fetch
        report,_=self.run_plan()
        self.assertEqual(report['status'],'partial')
        self.assertTrue(report['failures'])
        self.assertTrue(any(q['status']=='failed' for q in fresh.load(self.path/'audit'/'queries.json')))

    def test_doi_and_plan(self):
        self.assertEqual(search.identifiers('DOI (10.1234/S(42)9). 10.1234/S(42)9'),['10.1234/s(42)9'])
        for options in (dict(benchmarks=[SEED],seeds=[SEED]),dict(pages=55),dict(broad=[]),
                        dict(endpoint='private'),dict(seeds=['not a DOI'])):
            with self.assertRaises(ValueError):
                search.search_plan('topic',options)

    def test_new_topic_prepares_search_before_scaffolding_and_resumes(self):
        job=self.path/'job'
        def prepare():
            return fresh.prepare(job,'Hybrid fermentation',client=self.client,
                                 min_references=1,search_plan=PLAN)
        with patch.object(self.client,'fulltext',return_value=None):
            result=prepare()
            count=len(self.calls)
            self.assertEqual(result['status'],'PREPARED_UNACCEPTED')
            self.assertFalse(result['scientific_review_passed'])
            self.assertTrue((job/'workspace'/'search_coverage.json').exists())
            decisions=fresh.load(job/'literature_search'/'intake.json')
            self.assertEqual(decisions['10.1234/new'],'source_for_review')
            self.assertEqual(decisions['10.1234/extra'],'topic_screen')
            self.assertEqual(prepare(),result)
            self.assertEqual(len(self.calls),count)

    def test_failed_search_blocks_writing(self):
        def offline(url):
            raise TimeoutError()
        self.client.fetch=offline
        job=self.path/'blocked'
        result=fresh.prepare(job,'Hybrid fermentation',client=self.client,
                             min_references=1,search_plan=PLAN)
        self.assertEqual(result['status'],'BLOCKED_SEARCH_COVERAGE')
        self.assertFalse((job/'workspace'/'review_en.tex').exists())

    def test_missing_benchmark_is_reported_and_never_injected(self):
        plan = dict(PLAN, benchmarks=['10.1234/unseen'])
        report, rows = self.run_plan(plan)
        self.assertEqual(report['benchmark_check'], 'misses')
        self.assertNotIn('10.1234/unseen', rows)
        self.assertFalse(any('unseen' in url for url in self.calls))
        self.assertEqual(report['coverage']['benchmarks']['unmatched'],plan['benchmarks'])
        with self.assertRaises(ValueError):
            self.run_plan(dict(PLAN,validation=[BENCH]))

    def test_gateway_timeout_preserves_scope_of_fallback(self):
        def fetch(url):
            if 'ebi.ac.uk' in url and 'resultType=core' in url:
                raise TimeoutError()
            return self.fetch(url)
        self.client.fetch=fetch
        report,rows=self.run_plan()
        self.assertEqual(report['status'],'partial')
        log=fresh.load(self.path/'audit'/'queries.json')
        self.assertTrue(any(e['status']=='ok' and 'resultType=lite' in e['url'] for e in log))
        self.assertTrue(any(e['status']=='failed' and 'resultType=core' in e['url'] for e in log))
        self.assertIn('10.1234/version',rows)

    def test_modified_cache_cannot_silently_replace_search(self):
        self.run_plan()
        f=next((self.path/'cache').glob('*.json'))
        f.write_text('{}',encoding='utf8')
        with self.assertRaisesRegex(ValueError,'cache changed'):
            self.run_plan()

    def test_citation_only_leads_require_lookup_and_repository_items_stay_separate(self):
        rows = {'10.1234/c':dict(title='Hybrid fermentation study',doi='10.1234/c',
                 disposition='awaiting_screen',origins=[dict(provider='OpenAlex')]),
                '10.1234/p':dict(title='Hybrid fermentation lead',doi='10.1234/p',
                 disposition='awaiting_screen',type='posted-content',origins=[dict(provider='Crossref')])}
        with patch.object(self.client,'lookup',return_value={'doi':'10.1234/c'}) as lookup:
            self.assertEqual(list(search.intake(rows,self.client,'Hybrid fermentation')),[{'doi':'10.1234/c'}])
            lookup.assert_called_once_with('10.1234/c')

    def test_formal_launcher_freezes_term_lists_without_network(self):
        import fresh_launcher
        env=self.path/'local.env'
        env.write_text('private',encoding='utf8')
        plan=self.path/'terms.json'
        plan.write_text(json.dumps(PLAN),encoding='utf8')
        job=self.path/'worker'
        result=fresh_launcher.prepare(job,'Hybrid fermentation',env_file=env,search_plan=plan)
        frozen=Path(result['launch_directory'])
        self.assertTrue((frozen/'source/reviewforge-runtime/review_search.py').is_file())
        self.assertEqual(fresh.load(frozen/'invocation.json')['search_plan']['seeds'],[SEED])
        plan.write_text('{}',encoding='utf8')
        with self.assertRaisesRegex(ValueError,'changed'):
            fresh_launcher.prepare(job,'Hybrid fermentation',env_file=env,search_plan=plan)

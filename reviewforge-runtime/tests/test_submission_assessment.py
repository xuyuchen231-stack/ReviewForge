import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import fitz
import desktop_bridge
import submission_assessment as sa


class AssessmentTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.pdf = self.root / 'private-identity.pdf'
        with fitz.open() as doc:
            page = doc.new_page()
            page.insert_textbox((36, 36, 550, 810),
                'Private manuscript and identity\nSomeone <person@lab.test>\nAbstract\n' +
                'Models of process operations distinguish available evidence from applications. ' * 3 +
                '\n1\nIntroduction\n' + 'Observed trajectories constrain the model response. ' * 10 +
                '\nReferences\nSecret bibliography')
            doc.save(self.pdf)
        self.rows = [dict(pmid=str(i), title='Published comparison '+str(i), doi='10.1000/'+str(i),
                          author='Scientist', year='2024', journal='Example', short='Ex',
                          abstract=('Comparative research into bioprocess modelling with '+topic+'. ')*4)
                     for i,topic in enumerate(['tracking','design','observers'], 123456)]
        self.payloads = []

    def send(self, root, config, system, payload):
        self.payloads.append(payload)
        if 'abstracts' in payload:
            out = {k:dict(score=7, reason='清楚说明比较对象') for k in payload['abstracts']}
        else:
            out = {key:dict(score=8, page=1, anchor='Observed trajectories', risk='medium',
                             finding='测试结果的适用范围有限', action='注明留出工况和误差。')
                   for key in sa.WEIGHTS}
        return {'text':json.dumps(out), 'model':'fixture:free', 'finish_reason':'stop'}

    def run_assessment(self):
        with patch.object(sa, 'get_peers', return_value=self.rows), patch.object(sa, 'send', self.send):
            return sa.assess(self.pdf, 'Example', '123456 123457 123458', self.root/'local.env', self.root/'results')

    def test_blind_abstracts_and_local_binding(self):
        first = self.run_assessment()
        self.assertEqual(len(self.payloads), 2)
        packet = json.dumps(self.payloads[0])
        for s in ['private-identity', 'Scientist', 'Published comparison', 'Example', 'Someone',
                  'person@lab.test', '10.1000', '123456', 'Secret bibliography', 'candidate']:
            self.assertNotIn(s, packet)
        self.assertNotIn('Secret bibliography', json.dumps(self.payloads[1]))
        self.assertEqual(len(self.payloads[0]['abstracts']), 4)
        self.assertNotIn('Models of process operations', json.dumps(self.payloads[1]))
        self.assertTrue(Path(first['html']).is_file())
        self.assertEqual(first['score'], 80)
        again = self.run_assessment()
        self.assertEqual(again['reused'], 2)
        self.assertEqual(len(self.payloads), 2)
        self.assertEqual(first['html'], again['html'])
        self.assertFalse(list(self.root.rglob('job.json')))

    def test_excludes_self_duplicate_and_other_journal(self):
        rows = self.rows + [dict(self.rows[0], pmid='999998'),
                            dict(self.rows[0], pmid='999999', journal='Other', short='Other', doi='other')]
        keep = sa.select(rows, 'Example', 'Other title', self.rows[1]['abstract'])
        self.assertEqual({x['pmid'] for x in keep}, {'123456','123458'})

    def test_unknown_dispatch_not_repeated(self):
        with patch.object(sa, 'get_peers', return_value=self.rows), \
             patch.object(sa, 'send', side_effect=TimeoutError):
            with self.assertRaises(TimeoutError):
                sa.assess(self.pdf, 'Example', '123456 123457 123458', '', self.root/'results')
        with self.assertRaises(ValueError):
            self.run_assessment()
        self.assertEqual(self.payloads, [])

    def test_nonexistent_or_missing_evidence_cannot_score(self):
        with self.assertRaises(ValueError):
            sa.validate({}, {'pages':{'1':'abc'}})
        bad = {k:dict(score=8, page=1, anchor='word missing', risk='high',
                      finding='unsupported', action='test') for k in sa.WEIGHTS}
        with self.assertRaises(ValueError):
            sa.validate(bad, {'pages':{'1':'genuine text'}})
        with self.assertRaises(ValueError):
            sa.validate({'R':{'score':True,'reason':'abc'}}, {'abstracts':{'R':'sample'}})

    def test_rate_refusal_only_once_and_after_deadline(self):
        guard = self.root/'pending.json'
        guard.write_text(json.dumps(dict(binding='key', retry_after=260)))
        tracker = sa.TransportTracker(self.root,'key','reviewer',20)
        start = tracker.reserve('a:free',1,'primary')
        tracker.finish(start, 'REFUSED', http_status=429)
        with patch.object(sa.time, 'time', return_value=259):
            self.assertFalse(sa.retry_refused(self.root,'key'))
        with patch.object(sa.time, 'time', return_value=261):
            self.assertTrue(sa.retry_refused(self.root,'key'))
            self.assertFalse(sa.retry_refused(self.root,'other'))
            guard.write_text(json.dumps(dict(binding='key', retry_after=260, recovery=True)))
            self.assertFalse(sa.retry_refused(self.root,'key'))

    def test_bridge_assessment_does_not_require_or_resume_job(self):
        with patch.object(sa, 'assess', return_value={'status':'ASSESSED'}) as call:
            result = desktop_bridge.main(dict(action='assess', manuscript=str(self.pdf),
                venue='Example', pmids='123456,123457,123458', env_file='a.env'))
        self.assertEqual(result['status'], 'ASSESSED')
        self.assertIsNone(call.call_args.args[3])
        self.assertFalse(list(self.root.rglob('job.json')))

    def test_local_mode_reuses_both_steps_even_with_remote_selected_later(self):
        def run(ratings=None, config=None):
            return sa.assess(self.pdf, 'Example', '', config, self.root/'results', ratings)
        with patch.object(sa,'get_peers',return_value=self.rows), patch.object(sa,'send') as remote:
            result = run()
            for blind in [True,False]:
                self.assertEqual(result['blind'],blind)
                sheet = sa.read(Path(result['worksheet']))
                payload = sheet['packet']
                items = json.loads(self.send(None,None,None,payload)['text'])
                with self.assertRaises(ValueError):
                    run(dict(binding='obsolete', reviewer='local reader',items=items))
                result = run(dict(binding=sheet['binding'], reviewer='local reader',items=items))
            self.assertEqual(result['score'],80)
            self.assertEqual(run(config='other.env')['reused'],2)
            self.assertEqual(sa.read(Path(result['report']))['total_usage']['prompt_tokens'],0)
            remote.assert_not_called()

    def test_changed_body_keeps_panel_only(self):
        first = self.run_assessment()
        with fitz.open(self.pdf) as doc:
            doc[0].insert_text((30,30),'Another title')
            doc[0].insert_text((40,700),'New analytical observation.')
            new = self.root/'new.pdf'
            doc.save(new)
        self.pdf = new
        with patch.object(sa,'get_peers',return_value=self.rows), patch.object(sa,'send') as remote:
            current = sa.extract(new.read_bytes())
            current['pages']['1'] += ' Changed experimental conditions.'
            with patch.object(sa, 'extract', return_value=current):
                result = sa.assess(new, 'Example', home=self.root/'results')
            self.assertFalse(result['blind'])
            self.assertNotEqual(first['report'],result['worksheet'])
            remote.assert_not_called()

    def test_incomplete_peer_ids_fail_before_sending(self):
        with patch.object(sa,'get_peers',return_value=self.rows),patch.object(sa,'send') as remote:
            for ids in ('123456 123457 123458 123459','123456 123456 123457'):
                with self.assertRaises(ValueError):
                    sa.assess(self.pdf,'Example',ids,'local.env',self.root/'results')
            remote.assert_not_called()

    def test_review_type_and_retraction(self):
        def xml(kind):
            return '<PubmedArticle><MedlineCitation><Article><ArticleTitle>Study</ArticleTitle><PublicationTypeList><PublicationType>'+kind+'</PublicationType></PublicationTypeList></Article></MedlineCitation></PubmedArticle>'
        xml_data = '<PubmedArticleSet>'+xml('Review')+xml('Trial')+xml('Review</PublicationType><PublicationType>Systematic Review')+xml('Review').replace('</Article>','<CommentsCorrections RefType="RetractionIn"/></Article>')+'</PubmedArticleSet>'
        self.assertEqual(len(sa.parse_pubmed(xml_data)),1)

    def test_damaged_cached_ratings_cannot_trigger_repeat(self):
        self.run_assessment()
        receipt = next((self.root/'results'/'stages').glob('*/return.json'))
        original = sa.read(receipt)
        original['response']['text'] = '{}'
        sa.atomic_json(receipt,original)
        with self.assertRaises(ValueError):
            self.run_assessment()
        self.assertEqual(len(self.payloads),2)

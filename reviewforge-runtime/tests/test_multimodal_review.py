import hashlib
import json
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch


class MultimodalTests(unittest.TestCase):
    def image(self,root):
        import fitz
        doc=fitz.open();page=doc.new_page(width=100,height=80)
        page.insert_text((10,20),'Figure x')
        image=root/'page.png';page.get_pixmap().save(image);doc.close()
        return {'path':'page.png','sha256':hashlib.sha256(image.read_bytes()).hexdigest(),
                'width':100,'height':80,'page_id':'en:1'}

    def test_real_content_array_is_sent_and_free_vision_fallback_is_bounded(self):
        from multimodal_request import build_content
        from reviewforge import CompatibleAPI
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);image=self.image(root)
            content=build_content(root,[image],'actual text')
            api=CompatibleAPI({'RF_BASE_URL':'https://tokenharbor.ai/v1','RF_API_KEY':'fixture',
                'RF_WRITER_MODEL':'mimo-v2.6-flash:free','RF_REVIEWER_MODEL':'deepseek-v4.1-flash:free',
                'RF_FALLBACK_MODEL':'old-text-only:free'})
            api.weekly_accounts=None
            api._reviewforge_vision={'text_sha256':hashlib.sha256(b'actual text').hexdigest(),'content':content}
            sent=[]
            def response(request,timeout):
                sent.append(json.loads(request.data));return BytesIO(b'{"choices":[{"message":{"content":"visual result"},"finish_reason":"stop"}]}')
            with patch('reviewforge.open_chat_response',side_effect=response),patch.object(api,'transport_admission'):
                self.assertEqual(api.chat('system','actual text',role='reviewer'),'visual result')
            self.assertIsInstance(sent[0]['messages'][1]['content'],list)
            self.assertEqual(sent[0]['messages'][1]['content'][1]['type'],'image_url')
            self.assertTrue(sent[0]['messages'][1]['content'][1]['image_url']['url'].startswith('data:image/png;base64,'))
            self.assertNotIn('old-text-only',sent[0]['model'])

    def test_remote_path_escape_changed_hash_and_oversize_are_rejected(self):
        from multimodal_request import build_content
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);image=self.image(root)
            for bad in [dict(image,path='https://example.com/page.png'),dict(image,path='../page.png'),dict(image,sha256='bad')]:
                with self.assertRaises(ValueError):build_content(root,[bad],'text')
            with self.assertRaisesRegex(ValueError,'4 MiB'):
                build_content(root,[image],'x'*(4*1024*1024))

    def test_paid_or_unknown_modality_routes_cannot_send_images(self):
        from multimodal_request import validate_model
        for base,model in [('https://tokenharbor.ai/v1','deepseek-v4.1-flash'),
                           ('https://tokenharbor.ai/v1','text-only:free'),
                           ('https://other.example/v1','deepseek-v4.1-flash:free')]:
            with self.assertRaises(ValueError):validate_model(base,model)

    def export(self,root):
        import fitz
        build={}
        for language in ['en','zh']:
            doc=fitz.open();page=doc.new_page(width=200,height=160);page.insert_text((10,20),'Actual PDF page')
            pdf=root/(language+'.pdf');doc.save(pdf)
            image=root/(language+'.png');page.get_pixmap().save(image);doc.close()
            build[language]={'status':'CLEAN_COMPILE_PASS','pdf':str(pdf),'pdf_sha256':hashlib.sha256(pdf.read_bytes()).hexdigest(),
                             'pages':1,'page_previews':[str(image)],'page_preview_scale':1.0}
        return {'binding':'actual-export-binding','directory':str(root),'clean_builds':build}

    def test_every_actual_page_has_a_saved_visual_result_and_reuse_is_zero_calls(self):
        from visual_review import review_export,CHECKS
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);export=self.export(root);seen=[]
            def call(system,payload,role):
                seen.append(payload)
                self.assertEqual(role,'reviewer');self.assertIn('images',payload['visual_request'])
                return json.dumps({'pages':[{'id':p['id'],'checks':dict.fromkeys(CHECKS,True),'issues':[]} for p in payload['pages']]})
            result=review_export(export,root/'visual',call)
            self.assertEqual(result['status'],'MODEL_VISUAL_PASS');self.assertEqual(result['reviewed_pages'],2)
            again=review_export(export,root/'visual',lambda *args:self.fail('Accepted visual pages repeated'))
            self.assertEqual(again['binding'],result['binding']);self.assertEqual(len(seen),1)

    def test_negative_is_not_rerolled_and_bad_protocol_uses_only_two_attempts(self):
        from visual_review import review_export,CHECKS
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);export=self.export(root);calls=[]
            def reject(system,payload,role):
                calls.append(1)
                return json.dumps({'pages':[{'id':p['id'],'checks':dict.fromkeys(CHECKS,False),'issues':['Unreadable figure labels.']} for p in payload['pages']]})
            first=review_export(export,root/'negative',reject)
            self.assertEqual(first['status'],'VISUAL_REVISION_REQUIRED')
            review_export(export,root/'negative',lambda *args:self.fail('Unchanged negative rerolled'))
            self.assertEqual(len(calls),1)
            malformed=[]
            blocked=review_export(export,root/'malformed',lambda *args:(malformed.append(1) or 'not a verdict'))
            self.assertEqual(blocked['status'],'VISUAL_PROTOCOL_BLOCKED');self.assertEqual(len(malformed),2)
            review_export(export,root/'malformed',lambda *args:self.fail('Original visual budget refreshed'))

    def test_native_vision_tracker_counts_image_content_and_restores_text_route(self):
        from tests import test_fresh_review as fixture_module
        from fresh_admission import FreshAdmission
        from reviewforge import CompatibleAPI
        from visual_review import review_export,sender,CHECKS
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);ws,manifest=fixture_module.FreshReviewTests().fixture(root)
            fresh=FreshAdmission(ws,manifest);export_root=fresh.run/'export';export_root.mkdir()
            export=self.export(export_root)
            api=CompatibleAPI({'RF_BASE_URL':'https://tokenharbor.ai/v1','RF_API_KEY':'fixture',
                'RF_WRITER_MODEL':'mimo-v2.6-flash:free','RF_REVIEWER_MODEL':'deepseek-v4.1-flash:free',
                'RF_FALLBACK_MODEL':'deepseek-v4.1-flash:free'})
            api.weekly_accounts=None;api.transport_retry_root=ws/'physical_requests';api.transport_retry_cap=24
            api.health_path=root/'health.json';sent=[];text_sizes=[]
            def response(request,timeout):
                body=json.loads(request.data);sent.append(body)
                content=body['messages'][1]['content'];self.assertIsInstance(content,list)
                text=content[0]['text'];text_sizes.append(len(text))
                payload=json.loads(text)
                verdict={'pages':[{'id':p['id'],'checks':dict.fromkeys(CHECKS,True),'issues':[]} for p in payload['pages']]}
                return BytesIO(json.dumps({'choices':[{'message':{'content':json.dumps(verdict)},'finish_reason':'stop'}],
                    'usage':{'prompt_tokens':11,'completion_tokens':2,'total_tokens':13}}).encode())
            visual_root=export_root/'visual'
            with patch('reviewforge.open_chat_response',side_effect=response),patch.object(api,'transport_admission'),patch.object(api,'refresh_allowance_metadata'):
                result=review_export(export,visual_root,sender(api,fresh.state,fresh.path,visual_root),fresh.state,fresh.path)
            self.assertEqual(result['status'],'MODEL_VISUAL_PASS');self.assertEqual(len(sent),1)
            self.assertFalse(hasattr(api,'_reviewforge_vision'))
            self.assertEqual(fresh.state['strict_resume_budget']['reservations'],[])
            rows=[json.loads(line) for line in (ws/'physical_requests/requests.jsonl').read_text().splitlines()]
            starts=[r for r in rows if r['status']=='STARTED' and r['scope']=='transport']
            self.assertEqual(len(starts),1);self.assertGreater(starts[0]['input_chars'],text_sizes[0]+300)
            self.assertLess(len(json.dumps(sent[0]).encode()),4*1024*1024)

    def test_explicit_negative_or_issue_is_not_hidden_by_positive_checks(self):
        from visual_review import review_export,CHECKS
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);export=self.export(root);calls=[]
            def reject(system,payload,role):
                calls.append(1)
                return json.dumps({'accepted':False,'pages':[{'id':p['id'],'checks':dict.fromkeys(CHECKS,True),
                    'issues':['Citation visually detached.']} for p in payload['pages']]})
            result=review_export(export,root/'visual',reject)
            self.assertEqual(result['status'],'VISUAL_REVISION_REQUIRED');self.assertEqual(len(calls),1)


if __name__=='__main__':unittest.main()

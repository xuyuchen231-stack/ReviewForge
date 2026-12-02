import json
import shutil
import tempfile
import unittest
from pathlib import Path

from reviewforge import atomic_json
from translation_workflow import sha, translate_tex
from publication_versions import preserve_publication


class PublicationVersionTests(unittest.TestCase):
    def fixture(self, root):
        english=(r'\documentclass[twocolumn]{article}\title{Models}\begin{document}'
                 r'\section{Results}'+'\nGrowth increases.\n\n'+r'\end{document}')
        def call(system,payload,role):
            if role=='reviewer':return '\n'.join(x['id']+' 1111 -' for x in payload['units'])
            return ''.join('<u id="'+x['id']+'">'+x['text'].replace('Models','模型').replace('Results','结果').replace('Growth increases.','生长增加。')+'</u>' for x in payload['units'])
        workflow=root/'reports/bilingual_workflow'
        (root/'publication_english.tex').write_bytes(english.encode())
        chinese=translate_tex(english,root,call,context='ctx',state_directory=workflow)
        pub=root/'publication';pub.mkdir()
        old='旧版。\n'+chinese
        (pub/'review_en.tex').write_bytes(english.encode())
        (pub/'review_zh.tex').write_bytes(old.encode())
        (pub/'asset.txt').write_bytes(b'original scientific asset')
        atomic_json(pub/'translation_provenance.json',{'english_sha256':sha(english),'chinese_sha256':sha(old),'revision_scope_binding':'scope'})
        return english,chinese,workflow,pub,old

    def preserve(self,root,english,chinese,workflow):
        return preserve_publication(root,english,chinese,workflow,'ctx','scope')

    def test_only_reviewed_chinese_replacement_preserves_all_old_files(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);en,zh,w,p,old=self.fixture(root)
            before={x.name:x.read_bytes() for x in p.iterdir()}
            result=self.preserve(root,en,zh,w)
            archive=Path(result['archive'])
            self.assertFalse(p.exists())
            self.assertEqual({x.name:x.read_bytes() for x in archive.iterdir()},before)
            self.assertFalse(result['approval_created'])
            self.assertEqual(result['new_review_allowances'],0)

    def test_unchanged_current_publication_is_noop(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);en,zh,w,p,_=self.fixture(root)
            (p/'review_zh.tex').write_bytes(zh.encode())
            atomic_json(p/'translation_provenance.json',{'english_sha256':sha(en),'chinese_sha256':sha(zh),'revision_scope_binding':'scope'})
            before={x.name:x.read_bytes() for x in p.iterdir()}
            result=self.preserve(root,en,zh,w)
            self.assertEqual(result['status'],'UNCHANGED')
            self.assertEqual({x.name:x.read_bytes() for x in p.iterdir()},before)

    def test_unaccepted_or_forged_actual_receipt_cannot_archive(self):
        for mutation in ['unaccepted','receipt','response','candidate']:
            with self.subTest(mutation=mutation),tempfile.TemporaryDirectory() as folder:
                root=Path(folder);en,zh,w,p,_=self.fixture(root)
                state=json.loads((w/'workflow.json').read_text(encoding='utf-8'));key=next(iter(state['units']));row=state['units'][key]
                if mutation=='unaccepted':row['accepted']=False
                elif mutation=='receipt':row['receipt']['candidate_sha256']='0'*64
                elif mutation=='candidate':row['candidate']+='未审核内容。'
                else:
                    q=w/'responses'/(row['receipt']['receipt_sha256']+'.json')
                    response=json.loads(q.read_text(encoding='utf-8'));response['text']=key+' 1011 lost scope';atomic_json(q,response)
                atomic_json(w/'workflow.json',state)
                with self.assertRaises(ValueError):self.preserve(root,en,zh,w)
                self.assertTrue(p.exists())

    def test_changed_english_or_unreviewed_target_or_old_provenance_blocks(self):
        for mutation in ['english','target','provenance']:
            with self.subTest(mutation=mutation),tempfile.TemporaryDirectory() as folder:
                root=Path(folder);en,zh,w,p,_=self.fixture(root)
                if mutation=='english':en=en.replace('Growth','Uptake')
                elif mutation=='target':zh+='未经核验的段落。'
                else:
                    q=p/'translation_provenance.json';data=json.loads(q.read_text(encoding='utf-8'));data['chinese_sha256']='f'*64;atomic_json(q,data)
                with self.assertRaises(ValueError):self.preserve(root,en,zh,w)
                self.assertTrue(p.exists())

    def test_resume_after_rename_preserves_archive_without_api(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);en,zh,w,p,_=self.fixture(root)
            first=self.preserve(root,en,zh,w);archive=Path(first['archive'])
            before={x.name:x.read_bytes() for x in archive.iterdir()}
            p.mkdir();(p/'review_en.tex').write_bytes(en.encode())
            again=self.preserve(root,en,zh,w)
            self.assertEqual(again['status'],'RESUME_REBUILD')
            self.assertEqual({x.name:x.read_bytes() for x in archive.iterdir()},before)

    def test_interrupted_first_publication_build_resumes_only_its_bound_source(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);en,zh,w,p,_=self.fixture(root)
            p.rename(root/'preserved_fixture')
            self.assertEqual(self.preserve(root,en,zh,w)['status'],'NEW_PUBLICATION')
            p.mkdir();(p/'review_en.tex').write_bytes(en.encode())
            self.assertEqual(self.preserve(root,en,zh,w)['status'],'RESUME_REBUILD')
            (p/'review_en.tex').write_bytes(b'other manuscript')
            with self.assertRaises(ValueError):self.preserve(root,en,zh,w)

    def test_conflicting_archive_is_never_overwritten(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);en,zh,w,p,_=self.fixture(root)
            result=self.preserve(root,en,zh,w);archive=Path(result['archive'])
            shutil.copytree(archive,p)
            (archive/'asset.txt').write_bytes(b'conflicting archive')
            with self.assertRaises(ValueError):self.preserve(root,en,zh,w)
            self.assertEqual((archive/'asset.txt').read_bytes(),b'conflicting archive')
            self.assertTrue(p.exists())


if __name__=='__main__':unittest.main()

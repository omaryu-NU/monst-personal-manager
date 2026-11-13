import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('merge_gamewith_primary',ROOT/'scripts/merge_gamewith_primary.py')
m=importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
spec2=importlib.util.spec_from_file_location('install_gamewith_safe_merge',ROOT/'scripts/install_gamewith_safe_merge.py')
installer=importlib.util.module_from_spec(spec2); spec2.loader.exec_module(installer)


class SafeMergeTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.public=Path(self.tmp.name)
        (self.public/'character-icons').mkdir()
        self.old=[{'id':'7858','name':'Two for all','evolution':'獣神化・改',
                   'abilities':['アンチ重力バリア'],'hp':12345,'image':'https://external.example/old.png'}]
    def tearDown(self):self.tmp.cleanup()
    def test_bad_name_never_overwrites(self):
        rows,report=m.merge(self.old,[{'id':'7858','name':'モンストジェネレーション2017',
                                       'nameVerified':True}],self.public)
        self.assertEqual(rows[0]['name'],'Two for all')
        self.assertEqual(len(report['conflicts']),1)
        self.assertEqual(report['conflicts'][0]['resolution'],'existing_preserved_manual_review')
    def test_cosmetic_evolution_unchanged(self):
        rows,report=m.merge(self.old,[{'id':'7858','name':'Two for all','nameVerified':True,
                                       'evolution':'獣神化改'}],self.public)
        self.assertEqual(rows[0]['evolution'],'獣神化・改')
        self.assertEqual(len(report['conflicts']),0)
        self.assertEqual(len(report['cosmeticDifferences']),1)
    def test_fills_missing_but_preserves_existing(self):
        rows,report=m.merge(self.old,[{'id':'7858','name':'Two for all','nameVerified':True,
                                       'rarity':'6','abilities':['別アビリティ'],
                                       'hp':'999999'}],self.public)
        self.assertEqual(rows[0]['rarity'],'6')
        self.assertEqual(rows[0]['abilities'],['アンチ重力バリア'])
        self.assertEqual(rows[0]['hp'],12345)
        self.assertNotIn('ss',rows[0])
    def test_add_new_only_verified(self):
        rows,report=m.merge(self.old,[{'id':'9999','name':'追加キャラ','nameVerified':True},
                                       {'id':'9998','name':'unknown','nameVerified':False}],self.public)
        self.assertEqual(len(rows),2)
        self.assertEqual(report['added'],1)
        self.assertIn('9998',report['unverifiedGamewithIDs'])
    def test_local_icon_has_priority(self):
        (self.public/'character-icons'/'7858.jpg').write_bytes(b'jpeg')
        rows,report=m.merge(self.old,[{'id':'7858','name':'Two for all','nameVerified':True}],self.public)
        self.assertEqual(rows[0]['image'],'/character-icons/7858.jpg')
    def test_unverified_does_not_modify_record(self):
        rows,_=m.merge(self.old,[{'id':'7858','name':'偽','nameVerified':False}],self.public)
        self.assertEqual(rows,self.old)
    def test_idempotent_result(self):
        obs=[{'id':'7858','name':'Two for all','nameVerified':True,'rarity':'6'}]
        rows,_=m.merge(self.old,obs,self.public)
        twice,report=m.merge(rows,obs,self.public)
        self.assertEqual(rows,twice)
        self.assertEqual(report['added'],0)
    def test_read_write_schema(self):
        c=self.public/'catalog'; c.mkdir()
        m.dump_json(c/'characters-0001.json',{'version':1,'characters':self.old})
        m.dump_json(c/'manifest.json',{'count':1,'chunks':[{'path':'characters-0001.json','count':1}]})
        manifest,rows=m.read_catalog(c)
        m.write_snapshot(self.public/'preview',manifest,rows)
        self.assertEqual(m.read_catalog(self.public/'preview')[1],rows)
    def test_workflow_injection_idempotent(self):
        txt='      - name: Collect and verify catalog\n        run: echo collect\n' + installer.ANCHOR+'        run: echo audit\n'
        result=installer.patch(txt)
        self.assertIn('GAMEWITH_MERGE_ENABLED',result)
        self.assertEqual(result,installer.patch(result))
        self.assertLess(result.index('Apply safe GameWith merge'),result.index('Audit local catalog'))
    def test_workflow_unknown_structure_rejected(self):
        with self.assertRaises(ValueError):installer.patch('name: unknown\n')

if __name__=='__main__':unittest.main()

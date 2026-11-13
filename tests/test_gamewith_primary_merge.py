import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

PATH = Path(__file__).resolve().parents[1] / 'scripts' / 'merge_gamewith_primary.py'
spec = importlib.util.spec_from_file_location('merger', PATH)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


class MergeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.public = Path(self.temp.name)
        (self.public / 'character-icons').mkdir()
        self.old = [{'id':'112','name':'旧名','attribute':'火','hp':123,'abilities':['古い能力'],
                     'source':'https://game.technophere.com/monst/char/112/'}]

    def tearDown(self):
        self.temp.cleanup()

    def test_verified_name_and_rich_data_preserved(self):
        obs = [{'id':'112','name':'マーリック','nameVerified':True,'rarity':'5','abilities':[],
                'hp':'9999','source':'https://xn--eckwa2aa3a9c8j8bve9d.gamewith.jp/article/show/3634'}]
        rows, report = m.merge(self.old, obs, self.public)
        self.assertEqual(rows[0]['name'],'旧名')
        self.assertEqual(rows[0]['hp'],123)
        self.assertEqual(rows[0]['attribute'],'火')
        self.assertEqual(rows[0]['abilities'],['古い能力'])
        self.assertEqual(rows[0]['rarity'],'5')
        self.assertEqual(len(report['conflicts']),1)
        self.assertEqual(rows[0]['source'],self.old[0]['source'])

    def test_unverified_name_cannot_override(self):
        rows, report = m.merge(self.old,[{'id':'112','name':'不明','nameVerified':False}],self.public)
        self.assertEqual(rows[0]['name'],'旧名')
        self.assertEqual(report['unverifiedGamewithIDs'],['112'])

    def test_local_icon_selection(self):
        (self.public/'character-icons'/'112.jpg').write_bytes(b'jpegfixture')
        rows,_ = m.merge(self.old,[{'id':'112','name':'マーリック','nameVerified':True,'image':'https://other.invalid/foo'}],self.public)
        self.assertEqual(rows[0]['image'],'/character-icons/112.jpg')

    def test_no_guessed_remote_image(self):
        rows,report=m.merge([], [{'id':'999','name':'架空','nameVerified':True,'image':'https://invalid/x.png'}], self.public)
        self.assertNotIn('image',rows[0]);self.assertEqual(report['newWithoutLocalIconIDs'],['999'])

    def test_duplicate_rejected(self):
        with self.assertRaises(ValueError):
            m.merge([], [{'id':'1','name':'A','nameVerified':True}]*2, self.public)

    def test_existing_entries_not_dropped(self):
        rows,_=m.merge(self.old,[{'id':'444','name':'追加','nameVerified':True}],self.public)
        self.assertEqual([v['id'] for v in rows],['112','444'])

    def test_unsupported_fields_are_not_imported(self):
        rows,_=m.merge(self.old,[{'id':'112','name':'マーリック','nameVerified':True,'hp':999999,'attack':999999,'ss':'想像'}],self.public)
        self.assertEqual(rows[0]['hp'],123)
        self.assertNotIn('attack',rows[0]);self.assertNotIn('ss',rows[0])

    def test_preview_and_manifest_checks(self):
        catalog=self.public/'catalog';catalog.mkdir()
        m.dump_json(catalog/'characters-0001.json', {'version':1,'characters':self.old})
        m.dump_json(catalog/'manifest.json', {'schema':1,'count':1,'chunks':[{'path':'characters-0001.json','count':1}]})
        manifest,rows=m.read_catalog(catalog)
        self.assertEqual(len(rows),1)
        m.write_snapshot(self.public/'preview',manifest,rows)
        self.assertEqual(m.read_catalog(self.public/'preview')[1],rows)
        self.assertEqual(m.read_catalog(catalog)[1],self.old)

    def test_unsafe_chunk_path_rejected(self):
        catalog=self.public/'catalog';catalog.mkdir()
        m.dump_json(catalog/'manifest.json', {'count':1,'chunks':[{'path':'../secret.json','count':1}]})
        with self.assertRaises(ValueError):m.read_catalog(catalog)


if __name__=='__main__': unittest.main()

import csv
import hashlib
import json
import unittest
from tempfile import TemporaryDirectory
from services.audit_itip_update import report
from pathlib import Path
from services.build_itip import build, GATS, MFN, GATS_FIELDS, MFN_FIELDS

ROOT=Path(__file__).resolve().parents[1]

class ItipTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data=build()
    def test_exact_source_rows(self):
        for key,filename,fields in [('commitments',GATS,GATS_FIELDS),('mfn',MFN,MFN_FIELDS)]:
            path=ROOT/'data/services-itip'/filename
            with path.open(encoding='utf-8-sig',newline='') as f:
                original=list(csv.DictReader(f))
            result=self.data[key]
            self.assertEqual(len(original),len(result))
            self.assertEqual(self.data['source'][key]['sha256'],hashlib.sha256(path.read_bytes()).hexdigest())
            for i,(r,row) in enumerate(zip(original,result),1):
                self.assertEqual(row[2],i)
                self.assertEqual(row[3:],[r[k] for k in fields])
    def test_member_mapping_and_coverage(self):
        d=self.data
        self.assertEqual(d['coverage']['commitment_economies'],141)
        self.assertEqual(d['coverage']['mfn_economies'],93)
        self.assertEqual(d['coverage']['counts']['SAU'],{'commitments':131,'mfn':4})
        self.assertEqual(d['coverage']['unclassified_commitment_rows'],2)
        self.assertTrue(all(r[0]=='ITIP-EU25' for r in d['commitments'] if r[3]=='European Union 25'))
        self.assertFalse(any(r[0] in ('EU','GBR') for r in d['commitments']))
    def test_generated_snapshot(self):
        self.assertEqual(json.loads((ROOT/'docs/services-itip.json').read_text()),self.data)

    def test_read_only_audit(self):
        baseline=ROOT/'data/services-itip'/GATS
        unchanged=report(baseline,baseline,GATS_FIELDS,'commitments')
        self.assertEqual(unchanged['added_rows'],0)
        self.assertEqual(unchanged['removed_rows'],0)
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/'candidate.csv'
            with baseline.open(encoding='utf-8-sig',newline='') as src:
                rows=list(csv.DictReader(src))
            row=next(r for r in rows if r['Member']=='Saudi Arabia, Kingdom of' and r['SectorCode']=='1.A.a')
            row['MA3']+=' TEST CHANGE'
            with path.open('w',encoding='utf-8-sig',newline='') as dest:
                writer=csv.DictWriter(dest,fieldnames=GATS_FIELDS);writer.writeheader();writer.writerows(rows)
            changed=report(baseline,path,GATS_FIELDS,'commitments')
            self.assertEqual(changed['changed_economies'],{'SAU':{'removed':1,'added':1}})
            self.assertEqual(changed['saudi_changed_scopes'],['1.A.a'])

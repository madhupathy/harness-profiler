import unittest,tempfile
from pathlib import Path
from harness_profiler.core import *

def run(i,v,ok=True,viol=0,tokens=100):
    return Run(f'{i}-{v}',str(i),0,'m',v,'env','verify',100,ok,viol,tokens,0,0,.01,[Span('model',0,60),Span('tool',20,70),Span('tool',30,80)])
class Tests(unittest.TestCase):
    def test_overlap(self):
        p=profile(run(1,'a'));self.assertEqual(p['active_ms']['tool'],60);self.assertEqual(p['unattributed_ms'],20)
    def test_pair(self):
        rows=[run(i,v,tokens=100 if v=='a' else 50) for i in range(10) for v in ['a','b']];r=compare(rows,'a','b');self.assertEqual(r['gate'],'screen_pass');self.assertEqual(r['token_reduction'],.5)
    def test_policy(self): self.assertEqual(compare([run(1,'a'),run(1,'b',viol=1)],'a','b')['gate'],'blocked')
    def test_missing(self):
        r=run(1,'a');r.input_tokens=None;r.cached_tokens=None;self.assertIsNone(summarize([r])['tokens_per_success'])
    def test_failed_spend(self): self.assertEqual(summarize([run(1,'a'),run(2,'a',False)])['tokens_per_success'],200)
    def test_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'r.jsonl';save(p,[run(1,'a')]);self.assertEqual(load(p)[0].tokens,100)
    def test_unmatched(self): self.assertEqual(compare([run(1,'a'),run(2,'b')],'a','b')['matched_pairs'],0)
    def test_duplicate(self):
        with self.assertRaises(ValueError): compare([run(1,'a'),run(1,'a')],'a','b')
    def test_unmatched_cannot_pass(self):
        rows=[run(i,v) for i in range(10) for v in ['a','b']]+[run(11,'a')]
        self.assertEqual(compare(rows,'a','b')['gate'],'insufficient_evidence')
    def test_unmatched_violation_blocks(self):
        rows=[run(i,v) for i in range(10) for v in ['a','b']]+[run(11,'b',viol=1)]
        result=compare(rows,'a','b')
        self.assertEqual(result['gate'],'blocked')
        self.assertEqual(result['all_candidate_violations'],1)
    def test_missing_phase_is_not_observed_zero(self):
        r=run(1,'a');r.spans=[]
        p=profile(r)
        self.assertEqual(p['active_ms'],{})
        self.assertEqual(p['model_calls'],0)

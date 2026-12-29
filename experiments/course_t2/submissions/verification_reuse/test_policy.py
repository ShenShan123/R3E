import unittest
from functools import partial
from experiment import synthetic, replay, choose, read, COURSE

P,F,C,T,M,E='pass','functional_fail','compile_fail','timeout','missing_log','tool_error'


class Tests(unittest.TestCase):
    def case(self,seq,pick,calls,**opts):
        result=replay.evaluate(synthetic(seq),partial(choose,**opts))
        self.assertEqual(result['decision']['candidate_id'],pick)
        self.assertEqual(result['verification_order'],list(calls))
        self.assertEqual(result['decision']['status'],P if pick else 'no_verified_pass')
        self.assertFalse(result['false_accept'])

    def test_unknown_only(self):
        self.case([('A',T),('A',M),('A',E)],None,'012')

    def test_unknown_retry(self):
        for status in (T,M,E):
            self.case([('A',status),('A',P),('A',F)],'1','01')

    def test_fallback(self):
        self.case([('A',P),('B',F),('C',C)],'0','012')

    def test_all_failed(self):
        self.case([('A',C),('B',F),('B',F)],None,'012')

    def test_same_identity_drift(self):
        for status in (F,C):
            self.case([('A',status),('A',P),('A',P)],'1','01')

    def test_scope(self):
        self.case([('A',F),('AX',P),('AY',P)],None,'0')

    def test_full_key(self):
        self.case([('AX',P),('AY',P),('A',F)],None,'012',scope=False)

    def test_return_original_receipt(self):
        self.case([('A',P),('A',P),('A',T)],'0','0')

    def test_last_actual_pass(self):
        self.case([('A',P),('B',P),('A',P)],'1','01')

    def test_failure_hit_after_pass(self):
        self.case([('A',F),('B',P),('A',F)],'1','01')

    def test_zero_budget(self):
        self.case([('A',P),('B',P),('A',P)],None,'' ,budget=0)

    def test_budget_exhaustion(self):
        self.case([('A',C),('A',F),('B',P)],None,'01',budget=2)

    def test_no_cross_group_state(self):
        self.case([('A',P)],'0','0')
        self.case([('A',F)],None,'0')

    def test_disabled(self):
        self.case([('A',P),('A',P),('AX',P)],'1','012',reuse=False)

    def test_trace(self):
        events=[]
        self.case([('A',P),('A',P),('AY',P)],'0','0',trace=events)
        self.assertEqual([e['receipt'] for e in events],['0','0',None])

    def test_invalid_args(self):
        for opts in [dict(budget=-1),dict(negative='invalid')]:
            with self.assertRaises(ValueError):
                choose([],{},None,**opts)

    def test_official(self):
        groups=read(COURSE/'fixtures/records.json')['groups']
        a=replay.summarize([replay.evaluate(g,choose) for g in groups])
        self.assertEqual([a[k] for k in ['accepted','false_accept','lost_pass',
                         'verification_requests','repeated_identity_requests']],[4,0,0,19,2])


if __name__=='__main__':
    unittest.main(verbosity=2)

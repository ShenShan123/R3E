"""Recompute summaries from raw evidence and verify decision provenance."""
from experiment import read, replay, COURSE
from live import stats
from pathlib import Path
import sys, csv, statistics
out=Path(sys.argv[1])
groups=read(COURSE/'fixtures/records.json')['groups']
cases=read(out/'compare/per_group.json')
report=read(out/'compare/summary.json')
assert report['comparison']['meets_course_improvement']
print('policy,accepted,false_accept,lost_pass,requests,repeats,policy_ns')
for name,rows in cases.items():
    s=replay.summarize(rows)
    assert s==report['results'][name]
    print(name,*[s[k] for k in ('accepted','false_accept','lost_pass','verification_requests',
                                'repeated_identity_requests','policy_replay_ns')],sep=',')
traces=read(out/'analysis/full_adaptive.json')
for g,r,t in zip(groups,cases['student'],traces,strict=True):
    assert t['verification_order']==r['verification_order'] and t['decision']==r['decision']
    seen={}
    for c,e in zip(g['candidates'],t['trace'],strict=True):
        assert c['candidate_id']==e['candidate_id']
        if e['action']=='exclude':
            assert not replay.accepts(c,g['required'])
        elif e['action']=='verify':
            assert e['status']==c['status']
            seen[c['candidate_id']]=c
        else:
            a=seen[e['receipt']]
            assert replay.identity(a,replay.IDENTITY)==replay.identity(c,replay.IDENTITY)
            assert a['status']==e['status'] and (a['status']=='pass' or e['best'] is not None)
    cid=t['decision']['candidate_id']
    if cid: assert seen[cid]['status']=='pass' and replay.accepts(seen[cid],g['required'])
timing=read(out/'analysis/timings_ns.json')
print('Median replay ns', {k:statistics.median(v) for k,v in timing.items()})
live=out/'live'
if live.exists():
    rows=[read(p) for p in sorted(live.glob('pair_*.json'),key=lambda p:int(p.stem.split('_')[1]))]
    for i,pair in enumerate(rows):
        assert [x['arm'] for x in pair]==['baseline','adaptive'][::1 if i%2==0 else -1]
        for x in pair:
            expected=cases['latest_verified' if x['arm']=='baseline' else 'student'][:3]
            orders=[(a['group_id'],k) for a in expected for k in a['verification_order']]
            assert orders==[(l['group'],l['candidate_id']) for l in x['logs']]
            assert len(orders)==x['compiles']
            assert x['simulations']==sum(len(l['stages'])-1 for l in x['logs'])
            for l in x['logs']:
                g=next(g for g in groups if g['group_id']==l['group'])
                c=next(c for c in g['candidates'] if c['candidate_id']==l['candidate_id'])
                assert c['status']==l['status']
                st=l['stages']
                if l['status']=='compile_fail':
                    assert len(st)==1 and 0<st[0]['returncode']<=255 and 'error' in st[0]['stderr']
                else:
                    assert len(st)==2 and all(s['returncode']==0 for s in st)
                    assert ('Your Design Passed' in st[-1]['stdout'])==(l['status']=='pass')
    assert stats(rows)==read(live/'summary.json')
    print('Live pairs',len(rows),'median decrease (%)',round(stats(rows)['median_percent'],3))

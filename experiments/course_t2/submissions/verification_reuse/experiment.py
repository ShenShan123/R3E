"""Run ablations, bounded verification and exhaustive synthetic checks."""
import csv, json, itertools, sys, statistics, random, argparse, hashlib
from functools import partial
from pathlib import Path
from my_method import choose

HERE=Path(__file__).resolve().parent
COURSE=HERE.parents[1]
if not (COURSE/'replay.py').exists():
    COURSE=HERE.parents[3]/'course_snapshot/experiments/course_t2'
sys.path.insert(0,str(COURSE))
import replay


def read(path):
    return json.loads(path.read_text(encoding='utf8'))


def write(path,obj):
    path.write_text(json.dumps(obj,indent=2,ensure_ascii=False)+'\n',encoding='utf8')


CONFIG=read(HERE/'config.json')
OPTIONS=CONFIG['variants']


def synthetic(tokens):
    """One token per attempted check. X/Y mean other tests/config."""
    def h(v):
        return hashlib.sha256(v.encode()).hexdigest()
    required=dict(tests_sha256=h('t'),config_sha256=h('c'))
    rows=[]
    for i,(key,status) in enumerate(tokens):
        row=dict(candidate_id=str(i),rtl_sha256=h(key[0]),status=status,**required)
        if key.endswith('X'): row['tests_sha256']=h('changed')
        if key.endswith('Y'): row['config_sha256']=h('changed')
        rows.append(row)
    return dict(group_id='synthetic',origin='synthetic',required=required,candidates=rows)


def stress(out):
    # All ternary sequences over this declared 10-symbol alphabet, including drift.
    symbols=[('A',s) for s in sorted(replay.STATUSES)] + [
        ('B','pass'),('B','functional_fail'),('AX','pass'),('AY','pass')]
    dataset=[synthetic(x) for x in itertools.product(symbols,repeat=3)]
    write(out/'alphabet.json',symbols)
    results={}
    with (out/'synthetic.csv').open('w',encoding='utf8',newline='') as f:
        writer=csv.writer(f)
        writer.writerow(['index','policy','selected','calls','false_accept','lost_pass','eligible','order'])
        for name in ('baseline','old','adaptive','static','positive'):
            rows=[replay.evaluate(g,partial(choose,**OPTIONS[name])) for g in dataset]
            for i,r in enumerate(rows):
                writer.writerow([i,name,r['decision']['candidate_id'],r['verification_requests'],
                                 r['false_accept'],r['lost_pass'],bool(r['eligible_passing_candidates']),
                                 ' '.join(r['verification_order'])])
            results[name]=replay.summarize(rows)
    assert all(results['adaptive'][k]==0 for k in ('lost_pass','false_accept','strategy_errors'))
    write(out/'stress.json',results)


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--out',type=Path,required=True)
    out=p.parse_args().out
    out.mkdir(parents=True,exist_ok=False)
    doc=read(COURSE/'fixtures/records.json')
    replay.validate_records(doc)
    groups=doc['groups']
    summary=[]
    for budget in [None,*CONFIG['budgets']]:
        for name,opts in OPTIONS.items():
            rows=[]
            for group in groups:
                trace=[]
                row=replay.evaluate(group,partial(choose,**opts,budget=budget,trace=trace))
                row['trace']=trace
                assert row['verification_order']==[x['candidate_id'] for x in trace if x['action']=='verify']
                if budget is not None: assert row['verification_requests']<=budget
                if name=='baseline' and budget is None:
                    base=replay.evaluate(group,replay.latest_verified)
                    assert row['verification_order']==base['verification_order']
                    assert row['decision']['candidate_id']==base['decision']['candidate_id']
                rows.append(row)
            tag=str(budget or 'full')
            write(out/f'{tag}_{name}.json',rows)
            counts={key:sum(t['action']==key for r in rows for t in r['trace'])
                    for key in ('hit','exclude','budget')}
            summary.append(dict(cap=tag,policy=name,**counts,**replay.summarize(rows)))
    with (out/'summary.csv').open('w',encoding='utf8',newline='') as f:
        csvout=csv.DictWriter(f,fieldnames=list(summary[0]))
        csvout.writeheader()
        csvout.writerows(summary)
    times={'official':[],'adaptive':[]}
    rng=random.Random(CONFIG['seed'])
    for _ in range(CONFIG['replay_rounds']):
        strategies=[('official',replay.latest_verified),('adaptive',choose)]
        rng.shuffle(strategies)
        for name,fn in strategies:
            times[name].append(sum(replay.evaluate(g,fn)['policy_replay_ns'] for g in groups))
    write(out/'timings_ns.json',times)
    write(out/'medians_ns.json',{k:statistics.median(v) for k,v in times.items()})
    stress(out)
    print((out/'summary.csv').read_text().splitlines()[:7])


if __name__=='__main__':
    main()

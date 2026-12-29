"""Paired wall times on the official inputs. No tool outputs are shared across arms."""
import argparse
from datetime import datetime, timezone
from pathlib import Path
import json, sys, statistics as st, subprocess, shutil, platform
from time import perf_counter_ns as now
from experiment import COURSE, CONFIG, write, read, replay, choose, HERE
import collect as c


def prepare(meic,EXTRA):
    spec = read(COURSE / 'fixtures/collection.json')
    versions = {t: subprocess.check_output([t, '-V'], stderr=subprocess.STDOUT,
                                           text=True).splitlines()[0] for t in ('iverilog','vvp')}
    settings = dict(tools=versions, compile=c.COMPILE, simulate=c.SIMULATE,
                    timeout_seconds_per_process=c.TIMEOUT_SECONDS,
                    pass_line=c.PASS, failure_markers=c.FAIL_MARKERS)
    if EXTRA: settings['direct']=EXTRA
    config = c.digest(json.dumps(settings, sort_keys=True).encode())
    groups = []
    for g in spec['groups']:
        name = g['group_id']
        tb = c.frozen_bytes(meic,g['testbench'],g['testbench_sha256'])
        if g.get('time_zero_barrier'):
            mark = b'initial begin\n    for'
            assert tb.count(mark)==1
            tb = tb.replace(mark,b'initial begin\n    #0;\n    for')
        required = dict(tests_sha256=c.digest(tb), config_sha256=config)
        data, requests, expected = {}, [], {}
        for r in g['candidates']:
            rtl = c.frozen_bytes(meic if r['source']=='errorset' else c.REPO,
                                 r['path'],r['sha256'])
            if r['source']=='r3e_clean':
                mod = ('module verified_'+name).encode()
                assert rtl.count(mod)==1
                rtl = rtl.replace(mod,('module '+name).encode())
            cid = r['candidate_id']
            requests.append(dict(candidate_id=cid,rtl_sha256=c.digest(rtl),**required))
            data[cid]=(rtl,tb)
            expected[cid]=r['expected_status']
        groups.append((name,requests,required,data,expected))
    return groups,settings


def run(groups,arm):
    logs, choices = [], {}
    def verify(cid):
        result, stages = c.validate(*data[cid])
        logs.append(dict(group=name,candidate_id=cid,status=result,stages=stages))
        return result
    start = now()
    for name,req,required,data,_ in groups:
        choices[name] = (replay.latest_verified(req,required,verify) if arm=='baseline' else
                         choose(req,required,verify,**CONFIG['variants'][arm]))
    elapsed = now()-start
    for name,req,required,data,expected in groups:
        actual = {l['candidate_id']:l['status'] for l in logs if l['group']==name}
        if any(expected[k]!=v for k,v in actual.items()):
            raise RuntimeError((name,actual,expected,logs))
        assert actual[choices[name]['candidate_id']]=='pass'
        assert choices[name]['status']=='pass'
    stages = [s for l in logs for s in l['stages']]
    return dict(arm=arm, wall_ns=elapsed, compiles=len(logs), simulations=len(stages)-len(logs),
                compile_ns=sum(s['elapsed_ns'] for s in stages if s['command'][0]!='vvp'),
                vvp_ns=sum(s['elapsed_ns'] for s in stages if s['command'][0]=='vvp'),
                decisions=choices,logs=logs)


def stats(trials):
    by = {a:[next(x for x in pair if x['arm']==a) for pair in trials] for a in ('baseline','adaptive')}
    out={}
    for a,rows in by.items():
        out[a]={k:st.median(r[k] for r in rows) for k in
                ('compiles','simulations','wall_ns','compile_ns','vvp_ns')}
    ms=[(b['wall_ns']-a['wall_ns'])/1e6 for b,a in zip(*by.values())]
    pct=[100*(1-a['wall_ns']/b['wall_ns']) for b,a in zip(*by.values())]
    out.update(pairs=len(ms),faster=sum(d>0 for d in ms),median_saved_ms=st.median(ms),
               median_percent=st.median(pct),quartile_percent=st.quantiles(pct,method='inclusive'),
               paired_percent=pct)
    return out


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--meic',type=Path,required=True)
    p.add_argument('--out',type=Path,required=True)
    p.add_argument('--rounds',type=int,default=CONFIG['live_rounds'])
    p.add_argument('--direct',action='store_true')
    args=p.parse_args()
    extra={}
    if args.direct:
        import direct
        extra=direct.install(c)
    if args.rounds<2: p.error("at least two pairs")
    args.out.mkdir(parents=True,exist_ok=False)
    groups,settings=prepare(args.meic.resolve(),extra)
    write(args.out/'environment.json',dict(start_utc=datetime.now(timezone.utc).isoformat(),
          config=settings,python=platform.python_version(),platform=platform.platform(),
          hashes={t:c.digest(Path(shutil.which(t)).read_bytes()) for t in settings['tools']},
          inputs=[(n,r) for n,r,*_ in groups],model_calls=0))
    trials=[]
    for i in range(args.rounds):
        order=['baseline','adaptive'][::1 if i%2==0 else -1]
        pair=[run(groups,a) for a in order]
        trials.append(pair)
        write(args.out/f'pair_{i+1:02}.json',pair)
        print(i+1,[(x['arm'],round(x['wall_ns']/1e6,2)) for x in pair],flush=True)
    write(args.out/'summary.json',stats(trials))
    print(stats(trials))


if __name__=='__main__':
    main()

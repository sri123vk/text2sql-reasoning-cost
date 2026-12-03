"""Load-test analysis: accuracy, wall time, throughput (overall and steady state = middle 80% of completions),
latency p50/p95, steps, LLM s per question, and paired shared-vs-none / control comparisons with question and database-cluster bootstrap CIs.
Usage: python3 scripts/analysis/final/load_test_analysis.py results/final_load_test
"""
import json,random,statistics as st,sys,os,gzip
base=sys.argv[1] if len(sys.argv)>1 else '.'
def load(n):
    fn=f'{base}/{n}/scored.jsonl'
    rs=[json.loads(l) for l in (open(fn) if os.path.exists(fn) else gzip.open(fn+'.gz','rt'))]
    return {r['question_id']:r for r in rs}
def llm(r): return sum((s.get('llm') or {}).get('latency_s',0) or 0 for s in r.get('steps',[]))
runs=sorted(d for d in os.listdir(base) if os.path.isfile(f'{base}/{d}/scored.jsonl') or os.path.isfile(f'{base}/{d}/scored.jsonl.gz'))
R={n:load(n) for n in runs}
print(f"{'run':26s} {'n':>4s} {'EX%':>5s} {'wall_min':>8s} {'q/min':>6s} {'ss_q/min':>8s} {'lat_p50':>7s} {'lat_p95':>7s} {'steps':>5s} {'llm_s/q':>7s}")
for n in runs:
    rs=list(R[n].values()); t0=min(r['started_at'] for r in rs); t1=max(r['finished_at'] for r in rs)
    fin=sorted(r['finished_at'] for r in rs); k=len(fin)
    a,b=fin[int(.1*k)],fin[int(.9*k)]; ss=(int(.9*k)-int(.1*k))/((b-a)/60)
    lat=sorted(r['finished_at']-r['started_at'] for r in rs)
    print(f"{n:26s} {k:4d} {100*sum(r['correct'] for r in rs)/k:5.1f} {(t1-t0)/60:8.1f} {k/((t1-t0)/60):6.1f} {ss:8.1f} {lat[k//2]:7.1f} {lat[int(.95*k)]:7.1f} {st.mean(len(r.get('steps',[])) for r in rs):5.2f} {st.mean(map(llm,rs)):7.1f}")
def paired(A,B):
    qs=sorted(set(R[A])&set(R[B])); d=[100*(R[A][q]['correct']-R[B][q]['correct']) for q in qs]
    dbs=sorted({R[A][q]['db_id'] for q in qs}); by={x:[i for i,q in enumerate(qs) if R[A][q]['db_id']==x] for x in dbs}
    random.seed(0); m=lambda x:sum(x)/len(x); bs=[];cs=[]
    for _ in range(4000):
        bs.append(m([d[random.randrange(len(d))] for _ in d]))
        ci=[i for x in random.choices(dbs,k=len(dbs)) for i in by[x]]; cs.append(m([d[i] for i in ci]))
    bs.sort();cs.sort()
    both=sum(1 for q in qs if R[A][q]['correct'] and not R[B][q]['correct']); oth=sum(1 for q in qs if R[B][q]['correct'] and not R[A][q]['correct'])
    print(f"{A} vs {B}: n={len(qs)} dEX={m(d):+.1f} [{bs[100]:+.1f},{bs[3900]:+.1f}] dbcluster[{cs[100]:+.1f},{cs[3900]:+.1f}]  wins/losses {both}/{oth}")
for L in ('L16','L32','L64'):
    if f'load_shared_{L}' in R and f'load_none_{L}' in R: paired(f'load_shared_{L}',f'load_none_{L}')
for x in ('load_private_L64','load_shared_verifyoff_L64','load_shared_immediate_L64'):
    if x in R: paired('load_shared_L64',x)

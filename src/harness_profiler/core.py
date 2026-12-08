"""Versioned, content-free execution records and matched-run analysis."""
from dataclasses import dataclass, asdict, field
from collections import defaultdict
from pathlib import Path
from statistics import median
import json, math

KINDS = {'model','tool','context','queue','policy','checkpoint','orchestrator','eval','other'}
@dataclass(frozen=True)
class Span:
    kind: str
    start_ms: float
    end_ms: float
    name: str = ''
    def __post_init__(self):
        if self.kind not in KINDS or not all(math.isfinite(x) for x in (self.start_ms,self.end_ms)) or not 0 <= self.start_ms <= self.end_ms:
            raise ValueError('invalid span')

@dataclass
class Run:
    run_id: str
    task: str
    trial: int
    model: str
    variant: str
    environment: str
    verifier: str
    wall_ms: float
    success: bool
    policy_violations: int
    input_tokens: int | None = None
    output_tokens: int | None = None
    cached_tokens: int | None = None
    cost_usd: float | None = None
    spans: list[Span] = field(default_factory=list)
    schema_version: int = 1
    def __post_init__(self):
        if self.schema_version != 1 or not all(isinstance(x,str) and x for x in (self.run_id,self.task,self.model,self.variant,self.environment,self.verifier)):
            raise ValueError('invalid identity/schema')
        if type(self.success) is not bool or type(self.trial) is not int or self.trial < 0 or type(self.policy_violations) is not int or self.policy_violations < 0:
            raise ValueError('invalid outcome')
        if not math.isfinite(self.wall_ms) or self.wall_ms < 0: raise ValueError('invalid duration')
        for x in (self.input_tokens,self.output_tokens,self.cached_tokens):
            if x is not None and (type(x) is not int or x<0): raise ValueError('invalid token count')
        if self.cached_tokens is not None and (self.input_tokens is None or self.cached_tokens>self.input_tokens): raise ValueError('cached tokens must be subset of input')
        if self.cost_usd is not None and (not math.isfinite(self.cost_usd) or self.cost_usd<0): raise ValueError('invalid cost')
        if any(s.end_ms>self.wall_ms for s in self.spans): raise ValueError('span outside run')
    @property
    def key(self): return self.task,self.trial,self.model,self.environment,self.verifier
    @property
    def tokens(self): return None if self.input_tokens is None or self.output_tokens is None else self.input_tokens+self.output_tokens
    @property
    def accepted(self): return self.success and self.policy_violations==0

def save(path, runs):
    with Path(path).open('w',encoding='utf-8') as f:
        for r in runs: f.write(json.dumps(asdict(r),allow_nan=False)+'\n')

def load(path):
    runs=[]; ids=set()
    with Path(path).open(encoding='utf-8') as f:
        for n,line in enumerate(f,1):
            if not line.strip(): continue
            try:
                d=json.loads(line); d['spans']=[Span(**s) for s in d.get('spans',[])]; r=Run(**d)
                if r.run_id in ids: raise ValueError('duplicate run_id')
                ids.add(r.run_id); runs.append(r)
            except (TypeError,ValueError,KeyError) as e: raise ValueError(f'line {n}: {e}') from e
    return runs

def union_ms(intervals):
    total=0; end=0
    for a,b in sorted(intervals):
        total+=max(0,b-max(a,end)); end=max(end,b)
    return total

def profile(r):
    groups=defaultdict(list)
    for s in r.spans: groups[s.kind].append((s.start_ms,s.end_ms))
    return {'run_id':r.run_id,'wall_ms':r.wall_ms,'tokens':r.tokens,'model_calls':len(groups.get('model', [])),'tool_calls':len(groups.get('tool', [])), 'active_ms':{k:union_ms(v) for k,v in groups.items()}, 'unattributed_ms':r.wall_ms-union_ms([(s.start_ms,s.end_ms) for s in r.spans])}

def percentile(values,p):
    return sorted(values)[max(0,math.ceil(len(values)*p)-1)] if values else None

def summarize(runs):
    n=len(runs); accepted=sum(r.accepted for r in runs)
    def per_success(fn):
        vals=[fn(r) for r in runs]
        return sum(vals)/accepted if accepted and all(v is not None for v in vals) else None
    return {'runs':n,'success_rate':accepted/n if n else None,'violations':sum(r.policy_violations for r in runs),'p50_ms':median([r.wall_ms for r in runs]) if n else None,'p95_ms':percentile([r.wall_ms for r in runs],.95),'tokens_per_success':per_success(lambda r:r.tokens),'cost_per_success':per_success(lambda r:r.cost_usd),'mean_model_calls':sum(profile(r)['model_calls'] for r in runs)/n if n else None,'mean_tool_calls':sum(profile(r)['tool_calls'] for r in runs)/n if n else None}

def compare(runs, baseline, candidate, min_pairs=10):
    if baseline==candidate or min_pairs<1: raise ValueError('distinct variants and positive min_pairs required')
    groups={baseline:{},candidate:{}}
    for r in runs:
        if r.variant not in groups: continue
        if r.key in groups[r.variant]: raise ValueError('duplicate matched trial')
        groups[r.variant][r.key]=r
    b,c=groups[baseline],groups[candidate]; keys=sorted(b.keys() & c.keys()); br=[b[k] for k in keys]; cr=[c[k] for k in keys]
    bs,cs=summarize(br),summarize(cr)
    def reduction(metric):
        x,y=bs[metric],cs[metric]
        return (x-y)/x if x is not None and y is not None and x>0 else None
    lost=sum(x.accepted and not y.accepted for x,y in zip(br,cr))
    all_candidate_violations=sum(r.policy_violations for r in c.values())
    gate='blocked' if all_candidate_violations or lost else ('insufficient_evidence' if len(keys)<min_pairs or b.keys()!=c.keys() or not any(r.accepted for r in br) else 'screen_pass')
    return {'baseline':baseline,'candidate':candidate,'matched_pairs':len(keys),'unmatched_baseline':len(b)-len(keys),'unmatched_candidate':len(c)-len(keys),'baseline_metrics':bs,'candidate_metrics':cs,'lost_successes':lost,'all_candidate_violations':all_candidate_violations,'gate':gate,'token_reduction':reduction('tokens_per_success'),'cost_reduction':reduction('cost_per_success'),'p50_reduction':reduction('p50_ms'),'warning':'Descriptive paired screen only; no statistical non-inferiority claim or deployment approval.'}

def recommendations(result):
    out=[]; b=result['baseline_metrics']; c=result['candidate_metrics']
    if result['gate']!='screen_pass': out.append('Do not promote: investigate lost successes, policy violations or insufficient paired evidence.')
    if b['mean_tool_calls'] is not None and b['mean_tool_calls']>=4: out.append('Experiment: batch compatible read-only calls, use a sandboxed Bash or typed code-mode variant; keep scoped privileged tools.')
    if b['mean_model_calls'] is not None and b['mean_model_calls']>=4: out.append('Experiment: reduce repeated planning turns; compare lazy skills and a shorter prompt.')
    if result['token_reduction'] is not None and result['token_reduction']>0: out.append('Candidate used fewer tokens per verified success; repeat on held-out tasks and report uncertainty.')
    if not out: out.append('No strong hypothesis from these aggregate metrics. Inspect phase timings and collect more evidence.')
    return out

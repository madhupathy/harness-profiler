from dataclasses import replace, asdict
import unittest
from harness_profiler.ingest import VerifiedRun, from_otlp, from_langfuse
from harness_profiler.core import profile


def meta():
    return VerifiedRun('r','task-v1',0,'model-snapshot','structured','env-v1','verify-v1',True,0,'root',True,True)


def otel_span(id, parent, start, end, op, tokens=None):
    attrs = [{'key':'gen_ai.operation.name','value':{'stringValue':op}},
             {'key':'gen_ai.input.messages','value':{'stringValue':'SYNTHETIC_PRIVATE_MARKER'}}]
    if tokens is not None:
        for key, value in zip(('input_tokens','output_tokens','cache_read.input_tokens'),tokens):
            attrs.append({'key':'gen_ai.usage.'+key,'value':{'intValue':str(value)}})
    return {'spanId':id,'traceId':'t','parentSpanId':parent,'startTimeUnixNano':str(start*1000000),
            'endTimeUnixNano':str(end*1000000),'name':'SYNTHETIC_PRIVATE_MARKER','attributes':attrs}


def otlp(*spans):
    return {'resourceSpans':[{'scopeSpans':[{'spans':list(spans)}]}]}


def langfuse_row(id,parent,type,start,end,**kwargs):
    return dict(id=id,traceId='t',parentObservationId=parent,type=type,startTime=start,endTime=end,
                name='SYNTHETIC_PRIVATE_MARKER',input='SYNTHETIC_PRIVATE_MARKER',**kwargs)


class IngestTests(unittest.TestCase):
    def setUp(self):
        self.root=otel_span('root','',0,100,'invoke_agent')
        self.model=otel_span('m','root',10,70,'chat',(100,20,30))
        self.tool=otel_span('tool','root',60,90,'execute_tool')

    def test_otlp_usage_and_overlap(self):
        r=from_otlp(otlp(self.root,self.model,self.tool),meta())
        self.assertEqual((r.input_tokens,r.output_tokens,r.cached_tokens,r.wall_ms),(100,20,30,100))
        self.assertEqual(profile(r)['unattributed_ms'],20)
        self.assertNotIn('SYNTHETIC_PRIVATE_MARKER',str(asdict(r)))
        self.assertIsNone(r.cost_usd)

    def test_missing_usage_not_zero(self):
        r=from_otlp(otlp(self.root,self.model,otel_span('m2','root',70,80,'chat')),meta())
        self.assertIsNone(r.tokens)

    def test_nested_models_rejected(self):
        with self.assertRaises(ValueError):
            from_otlp(otlp(self.root,self.model,otel_span('m2','m',20,30,'chat',(1,2,0))),meta())

    def test_duplicate_rejected(self):
        with self.assertRaises(ValueError): from_otlp(otlp(self.root,self.model,self.model),meta())

    def test_partial_rejected(self):
        with self.assertRaises(ValueError): from_otlp(otlp(self.root,self.model),replace(meta(),complete=False))

    def test_missing_parent_rejected(self):
        with self.assertRaises(ValueError): from_otlp(otlp(self.root,otel_span('m','absent',10,20,'chat')),meta())

    def test_verifier_controls_success(self):
        r=from_otlp(otlp(self.root,self.model),replace(meta(),success=False))
        self.assertFalse(r.accepted)

    def test_langfuse(self):
        root=langfuse_row('root',None,'AGENT','2026-01-01T00:00:00Z','2026-01-01T00:00:01Z')
        gen=langfuse_row('m','root','GENERATION','2026-01-01T00:00:00.1Z','2026-01-01T00:00:00.8Z',inputUsage=40,outputUsage=20,totalCost='0.01')
        r=from_langfuse([root,gen],meta())
        self.assertEqual(r.tokens,60)
        self.assertEqual(r.wall_ms,1000)
        self.assertIsNone(r.cost_usd)
        self.assertNotIn('SYNTHETIC_PRIVATE_MARKER',str(asdict(r)))
        self.assertIsNone(from_langfuse([root,gen],replace(meta(),usage_is_tokens=False)).tokens)

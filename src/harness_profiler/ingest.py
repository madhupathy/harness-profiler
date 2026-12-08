"""Offline, content-minimizing adapters. Only complete, verified runs are comparable."""
from dataclasses import dataclass
from datetime import datetime, timezone
from collections.abc import Mapping
from .core import Run, Span


@dataclass(frozen=True)
class VerifiedRun:
    """Trusted sidecar; never infer success from an HTTP or span status."""
    run_id: str
    task: str
    trial: int
    model: str
    variant: str
    environment: str
    verifier: str
    success: bool
    policy_violations: int
    root_id: str
    complete: bool
    usage_is_tokens: bool = False


@dataclass(frozen=True)
class _Observation:
    id: str
    trace: str
    parent: str | None
    start_ns: int
    end_ns: int
    kind: str
    input_tokens: int | None = None
    output_tokens: int | None = None
    cached_tokens: int | None = None


def _uint(value):
    if value is None:
        return None
    if type(value) is int and value >= 0:
        return value
    if isinstance(value, str) and value.isascii() and value.isdecimal():
        return int(value)
    raise ValueError('invalid integer metric')


def _timestamp(value):
    if not isinstance(value, str):
        raise ValueError('expected timezone-aware ISO timestamp')
    dt = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if dt.tzinfo is None:
        raise ValueError('timezone required')
    delta = dt - datetime(1970, 1, 1, tzinfo=timezone.utc)
    return ((delta.days * 86400 + delta.seconds) * 1000000 + delta.microseconds) * 1000


def _required_id(value):
    if not isinstance(value, str) or not value:
        raise ValueError('missing observation identity')
    return value


def _normalize(rows, verified):
    if verified.complete is not True:
        raise ValueError('complete export and independent verification required')
    if not rows or len({r.trace for r in rows}) != 1:
        raise ValueError('one complete trace required')
    by_id = {r.id: r for r in rows}
    if len(by_id) != len(rows):
        raise ValueError('duplicate observation ID')
    root = by_id.get(verified.root_id)
    if root is None or root.kind in {'model', 'tool'} or root.start_ns is None or root.end_ns is None or root.end_ns < root.start_ns:
        raise ValueError('invalid application root')
    # An explicit application root may have an external parent; its descendants must be present.
    for r in rows:
        if r.start_ns is None or r.end_ns is None or not root.start_ns <= r.start_ns <= r.end_ns <= root.end_ns:
            raise ValueError('observation outside root interval')
        if r.id == root.id:
            continue
        seen = {r.id}
        p = r.parent
        while p != root.id:
            if p not in by_id or p in seen:
                raise ValueError('missing parent or cycle; export application subtree only')
            seen.add(p)
            ancestor = by_id[p]
            if r.kind == 'model' and ancestor.kind == 'model':
                raise ValueError('nested model spans would double count usage; deduplicate upstream')
            p = ancestor.parent
    children = [r for r in rows if r.id != root.id]
    models = [r for r in children if r.kind == 'model']
    def total(field):
        values = [getattr(r, field) for r in models]
        return sum(values) if values and all(v is not None for v in values) else None
    def relative(ns):
        return (ns - root.start_ns) / 1e6
    return Run(verified.run_id, verified.task, verified.trial, verified.model,
               verified.variant, verified.environment, verified.verifier,
               relative(root.end_ns), verified.success, verified.policy_violations,
               total('input_tokens'), total('output_tokens'), total('cached_tokens'),
               None,
               [Span(r.kind, relative(r.start_ns), relative(r.end_ns), r.kind) for r in children])


_OTEL_MODEL = {'chat', 'text_completion', 'generate_content', 'embeddings'}
_OTEL_PHASE = {'execute_tool': 'tool', 'retrieval': 'context', 'invoke_agent': 'orchestrator',
               'create_agent': 'orchestrator'}


def from_otlp(document: Mapping, verified: VerifiedRun) -> Run:
    """Read OTLP/HTTP JSON resourceSpans. Drop all names, content and unknown attributes."""
    rows = []
    for resource in document['resourceSpans']:
        for scope in resource['scopeSpans']:
            for span in scope['spans']:
                # OTLP AnyValue JSON attributes; never copy arbitrary attribute values.
                items = span.get('attributes', [])
                attrs = {a['key']: a['value'] for a in items}
                if len(attrs) != len(items):
                    raise ValueError('duplicate span attribute')
                op = attrs.get('gen_ai.operation.name', {}).get('stringValue')
                kind = 'model' if op in _OTEL_MODEL else _OTEL_PHASE.get(op, 'other')
                def usage(key):
                    return _uint(attrs.get(key, {}).get('intValue')) if kind == 'model' else None
                rows.append(_Observation(_required_id(span['spanId']), _required_id(span['traceId']),
                                         span.get('parentSpanId') or None,
                                         _uint(span['startTimeUnixNano']), _uint(span['endTimeUnixNano']), kind,
                                         usage('gen_ai.usage.input_tokens'), usage('gen_ai.usage.output_tokens'),
                                         usage('gen_ai.usage.cache_read.input_tokens')))
    return _normalize(rows, verified)


_LANGFUSE_PHASE = {'GENERATION': 'model', 'EMBEDDING': 'model', 'TOOL': 'tool',
                   'RETRIEVER': 'context', 'AGENT': 'orchestrator', 'CHAIN': 'orchestrator',
                   'EVALUATOR': 'eval', 'GUARDRAIL': 'policy'}


def from_langfuse(observations: list[Mapping], verified: VerifiedRun) -> Run:
    """Read complete v2 observation rows, already paginated and scoped to one application root.

    Cost is left unknown; model observation cost is not full execution cost.
    Usage unit must be explicitly confirmed to be tokens by the caller.
    """
    rows = []
    for obs in observations:
        kind = _LANGFUSE_PHASE.get(obs['type'], 'other')
        def usage(key):
            return _uint(obs.get(key)) if kind == 'model' and verified.usage_is_tokens is True else None
        rows.append(_Observation(_required_id(obs['id']), _required_id(obs['traceId']),
                                 obs.get('parentObservationId') or None,
                                 _timestamp(obs['startTime']), _timestamp(obs['endTime']), kind,
                                 usage('inputUsage'), usage('outputUsage')))
    # The shared schema cost_usd is total execution cost, not just model cost.
    # Keep it unknown until a trusted full-cost attribution contract exists.
    return _normalize(rows, verified)


def main():
    """Local single-trace import. Never contacts a backend or model provider."""
    import argparse
    import json
    from pathlib import Path
    from .core import save
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("format", choices=["otlp", "langfuse"])
    parser.add_argument("trace", type=Path)
    parser.add_argument("verification", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("output already exists; choose a new path")
    raw = json.loads(args.trace.read_text(encoding="utf-8"))
    sidecar = VerifiedRun(**json.loads(args.verification.read_text(encoding="utf-8")))
    row = (from_otlp if args.format == "otlp" else from_langfuse)(raw, sidecar)
    save(args.output, [row])

if __name__ == "__main__":
    main()

# Offline trace ingestion
Import one complete application subtree at a time using a trusted independent verification sidecar:
```sh
python -m harness_profiler.ingest otlp trace.json verification.json run.jsonl
python -m harness_profiler.ingest langfuse observations.json verification.json run.jsonl
```
Sidecar example (synthetic only):
```json
{"run_id":"fixture-run-1","task":"fixture-v1","trial":0,"model":"exact-model-snapshot","variant":"structured","environment":"fixture-env-v1","verifier":"independent-verifier-v1","success":true,"policy_violations":0,"root_id":"root","complete":true,"usage_is_tokens":true}
```
Caller must establish completeness (including pagination), trusted verdict, reported policy violations, exact versions and units. Do not declare success from span status. Use only approved local exports, preferably pre-redacted. Raw span names, I/O and arbitrary attributes are not included in normalized output; IDs in sidecar must be opaque. The adapter is not a general-purpose redaction service.
OTLP: resourceSpans/scopeSpans/spans, nanos timestamps, selected gen_ai operation and usage fields. Langfuse: v2 observation rows as JSON array, complete pages and one application subtree; token units must be confirmed. Do not assume every model operation is recognized or every call is instrumented. Nested model spans are rejected. Cost stays unknown rather than counting model-only charges as total cost. Unknown types map to other. No live API or credentials.
References: https://opentelemetry.io/blog/2026/genai-observability/ and https://langfuse.com/docs/api-and-data-platform/features/public-api .

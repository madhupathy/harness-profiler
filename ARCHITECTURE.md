# Architecture
Normalized Run and Span records -> validation -> timing interval aggregation -> matched comparison -> quality and policy screen -> recommendations.
The profiler must not depend on the runtime, chat or benchmark packages. Match exact model snapshot, task and verifier versions, environment, and trial. Do not confuse inclusive phase time with wall-clock time. Recommendations are experiment hypotheses, not causal claims.
Future: content-free OTLP and Langfuse adapters, repeated-trial statistics, path analysis and evidence IDs. Public inspiration: Philipp Schmid, I deleted 90% of my harness (And It Got Better), https://www.youtube.com/watch?v=AnUH-wLTizU .

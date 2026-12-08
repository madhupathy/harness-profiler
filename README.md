# Harness Profiler

Framework-neutral profiling and paired evaluation of agent harnesses. Part of Harness Lab.

Python 3.11+. Install locally: `python -m pip install -e .`. Run `harness-profiler runs.jsonl --baseline structured --candidate bash`.

Records carry task, trial, exact model, environment and verifier identities. Cost and tokens per verified success include failed attempts; missing usage is not zero. Phase interval unions may overlap; they are not a critical path. The screening gate is descriptive, not statistical non-inferiority or deployment approval.

Only use approved, content-free telemetry. Experimental; no production support or license grant is implied. See ARCHITECTURE.md and SECURITY.md.

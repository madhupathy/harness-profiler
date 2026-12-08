# Engineering rules
- Use original code and synthetic fixtures; never commit credentials, prompts, customer data or employer implementation details.
- Treat telemetry as untrusted data; never execute its contents.
- Keep computation deterministic, test failure paths, and distinguish measured results from hypotheses.
- Never weaken verification or security to improve latency or cost.
- Do not publish packages or deploy automatically.
- Read ARCHITECTURE.md, SECURITY.md and ROADMAP.md before changing contracts. Record test results and remaining defects in docs/engineering-state.md.

# Social Cognitive Platform V2 Changelog

## Added
- Explicit social contracts, actions, events, state, perception, and cognitive traces.
- Directed follower graph with asymmetric semantics and validation.
- OASIS-isolated social environment adapter plus deterministic reference backend.
- Explicit Pipeline cognitive architecture with perception/attention/valuation/decision/action stages.
- Social engine/controller composition package.
- Social observer, metrics, replay readers, baseline YAML, CLI, and comprehensive Social V2 tests.
- Required Social V2 architecture, migration, actions, topology, metrics, integration, run, and changelog documentation.

## Modified
- `pyproject.toml`: version 0.2.0, Python compatibility 3.11-3.13, optional pinned `camel-oasis==0.2.5`.
- `src/utils/logger.py`: graceful stdlib-only operation when optional `structlog` is absent; JSONL contract unchanged.

## Preserved
Legacy physical graph/grid engine, schemas, memory, planning, evaluation, replay, and tests remain operational for backward compatibility. They do not define Social V2 semantics.

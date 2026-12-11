# Social Cognitive Platform V2 Architecture

Primary research path:

```text
Experiment Controller
  -> configured population only
  -> modular memory/planning boundary (legacy interfaces preserved)
  -> PipelineCognitiveArchitecture
     Perception -> Attention -> Valuation -> Decision -> Action
  -> SocialAction
  -> OasisSocialEnvironmentAdapter
  -> directed follower graph + chronological feed + social state
  -> SocialEvent
  -> next SocialPerception
  -> observer/logs/evaluation/replay
```

## Scientific separation

- Environment determines visibility and validates/mutates social state; it never chooses behavior.
- Pipeline cognition reads immutable perceptions and returns a proposed `SocialAction`; it cannot mutate the environment.
- OASIS integration is isolated in `src/environments/adapters/oasis_social_adapter.py`.
- The verified reference backend is deterministic and synthetic. No real X/Twitter API, scraping, or external accounts are used.
- Memory and planning interfaces remain independent of OASIS. Social V2 currently uses a transparent deterministic Pipeline baseline so cognitive stages are inspectable.
- Future Parallel/Feedback/Hierarchical cognition can replace `PipelineCognitiveArchitecture` without changing environment schemas or topology.

## Ownership

The social environment owns posts, likes, follower state, exposure records, validation, and executed events. Research artifacts own config, cognitive traces, event logs, exposures, metrics, provenance, and replay-readable snapshots. OASIS databases, when enabled in a compatible runtime, are environment state stores and are not cognitive memory.

# Running Social Cognitive Platform V2

From the repository root:

```bash
python run_social_simulation.py --config configs/social_v2_baseline.yaml --runs-root runs/social_v2
```

The baseline uses 5 configured agents, 12 ticks, seed 42, static directed follower topology, chronological feed, Pipeline cognition, and the neutral library-hours topic. If OASIS is unavailable, `backend: auto` selects the deterministic reference backend. For strict dependency checking set `environment.backend: oasis`; construction fails explicitly when the package is absent.

Artifacts: `social_config.json`, `social_provenance.json`, `social_events.jsonl`, `exposures.jsonl`, `cognitive_trace.jsonl`, `social_snapshot.json`, and `social_evaluation.json`.

# Social Cognitive Platform (V3)

**A deterministic research prototype for studying internal cognitive organization in generative agents.**

This repository accompanies exploratory work on cognitive architectures, memory, beliefs, goals, and action selection in a controlled social simulation. It supports an engineering evaluation of four within-agent configurations—**pipeline**, **parallel**, **feedback**, and **hierarchical**—and an optional dynamic selector. The environment and reference cognitive components are deterministic and primarily rule-based. **This is not a demonstrated self-improving LLM agent, a validated social model, or a completed proof that one architecture is superior.**

## Research motivation

How does the arrangement and coordination of shared cognitive components influence an agent's decisions, behavioral traces, and resource use when the task and environment are controlled?

The platform is used to prototype that question, inspect implementation contracts, and test evaluation instrumentation. Its engineered scenarios are not yet a general-purpose benchmark. This prototype is separate from the planned final master's-thesis evaluation.

## Implemented capabilities

- Separate agent state, attributed beliefs, observation/attention, memory screening, goals, and feedback.
- Four architecture configurations using common reference components; fixed and dynamic architecture selection.
- Goal lifecycle including progress evidence, completion and expiry, and provenance tracing.
- Synthetic social environment with configurable follower graph and social actions.
- Paired-seed comparisons, fixed-input decision probes, simulation event logs, and sample traces.
- In-memory / mock LLM paths suitable for reproducible engineering tests (not an external language model evaluation).

## Quick start

Requires **Python 3.11–3.13**. From this directory:

```bash
python -m venv .venv
# Linux/macOS: source .venv/bin/activate
# Windows: .venv\Scripts\activate
python -m pip install -e '.[dev]'
python -m pytest -q
python run_social_simulation.py --config configs/social_cognitive_fixed.yaml
python run_cognitive_comparison.py --output runs/cognitive_comparison
python run_cognitive_probes.py --output runs/probes
```

The program writes run-specific artifacts beneath `runs/` (ignored by Git). The bundled `examples/verified_outputs/` directory contains reference outputs shipped with the project; regenerate your own results instead of assuming they will match a different environment.

## Repository map

| Directory | Responsibility |
| --- | --- |
| `src/core/` | simulation engine, configuration and run controller |
| `src/modules/cognition/` | cognitive state, policies and architecture orchestration |
| `src/modules/memory/`, `src/modules/planning/`, `src/modules/behavior/` | reference cognitive components |
| `src/social/`, `src/environments/` | social world and environment adapters |
| `tests/` | contract, engine, cognition, evaluation and replay tests |
| `configs/` | baseline, fixed and dynamic experiment configurations |
| `docs/` | architecture, contracts, audits, guides and methodology |
| `examples/verified_outputs/` | examples of previously captured, explicitly scoped runs |

## Verification status

- On **2026-12-10**, the provided V3 archive was extracted and tested in a local environment using `python -m pytest -q`: **252 tests passed**.
- These tests verify implementation behavior under their fixtures. They do **not** establish external validity, statistical superiority of an architecture, production safety or effectiveness of a real LLM.
- The source's earlier engineering report (`docs/VALIDATION_COGNITIVE_V3.md`) documents its own validation scenarios and limitations. No new model-training or real-OASIS experiments were performed for this portfolio preparation.

## Research limitations and next steps

The current rule-based components and synthetic labels are engineering references. Claims about autonomous learning, safety, emotional states, human-like cognition, and multi-task generalization require separately designed experiments and cannot be inferred from these tests. Near-term work is to define independent task cases, pre-register evaluation metrics, track cost per decision, and compare architectures with well-scoped controls. See [Research scope](docs/RESEARCH_SCOPE_EN.md).

## Authorship and collaboration

This is a **group-platform / multi-component research artifact**, not a claim that every module was authored independently by the portfolio owner. Project contributions should be attributed according to actual commits, team agreements and module ownership. See `docs/ARTIFACT_OWNERSHIP.md` for engineering writer responsibilities; those responsibilities do not themselves establish intellectual authorship. The project owner has confirmed permission to publish the collaborative work; see [Contributions](CONTRIBUTIONS.md) for research roles and scope.

## More information

- [Research contributions](CONTRIBUTIONS.md)
- [Publication checks](docs/PUBLICATION_REVIEW.md)
- [Persian quick start](QUICK_START_FA.md)
- [Full original V3 README and historical baseline notes](docs/README_ORIGINAL_V3.md)
- [Architecture details](docs/ARCHITECTURE.md)
- [V3 validation report](docs/VALIDATION_COGNITIVE_V3.md)
- [Research scope and evidence](docs/RESEARCH_SCOPE_EN.md)
- [Documentation and publication checklist](docs/PORTFOLIO_PUBLICATION_CHECKLIST.md)

**License:** No open-source license is asserted in this snapshot. All rights remain with their respective authors until a license is explicitly agreed upon.

# Research scope and evidence boundaries

## What is implemented

The current V3 codebase provides a social simulation, per-agent cognitive state and reference rules, four within-agent architecture configurations, a selector, logging, goal accounting, and deterministic regression and contract tests.

## What is under study

The proposed master’s thesis asks whether and under which controlled task/resource conditions architecture configuration changes decision quality, coherence, coordination errors, and computational cost. The intended thesis involves clearly defined task instances, common base components, trace-level metrics, paired comparison, and an ablation of a selected coordination mechanism.

**This codebase should not be presented as final thesis results.** The examples demonstrate integration and test contracts, not universal architectural superiority. A distinct future idea—a fixed, integrated hybrid architecture with self-evaluation—is also not implemented or experimentally established here.

## Reproducible evaluation plan

1. Define tasks, admissible actions, goals, constraints and success criteria in advance.
2. Hold the model/provider, reference components, and initial information fixed where feasible.
3. Compare pipeline, parallel, feedback and hierarchical configurations across multiple seeds and independent task instances.
4. Log decision quality, stale-information/coordination events, wall-clock time, model calls and token usage; distinguish simulated from externally metered costs.
5. Separate development tasks from final evaluation, report confidence/uncertainty appropriately, and avoid treating repeated runs on one instance as independent task samples.
6. Record failures and limitations, not only successful trajectories.

## Attribution note

Internal roles in this platform (e.g., module owners, documentation writers) may reflect collaborative work; clarify actual individual contributions in the CV and any public README before publication. Do not imply sole authorship of the platform without supporting evidence.

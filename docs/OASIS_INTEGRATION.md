# OASIS Integration

Target/pinned optional dependency: `camel-oasis==0.2.5`; project Python target is 3.11-3.13. Current public OASIS documentation exposes Twitter environments, `ManualAction`/`SingleAction`-style externally supplied actions, and an agent graph. The critical research rule is that Social V2 never submits `LLMAction` and never delegates action selection to OASIS.

All OASIS-specific imports are confined to the environment adapter layer. Platform cognition produces typed `SocialAction` values first. The adapter validates them before any backend execution. Population equality is asserted by the controller and tested.

## Runtime status in this delivered build

The execution sandbox used for this migration could not install `camel-oasis` because outbound package access is disabled. Therefore the complete automated verification uses the deterministic reference backend (`backend: auto` falls back when OASIS is unavailable). This backend implements the same controlled social semantics and is the source used for the included reproducibility tests.

The project metadata pins the intended OASIS version under the `oasis` extra. Real OASIS execution must be acceptance-tested in an environment where `camel-oasis==0.2.5` can be installed before claiming backend-level equivalence. No OASIS autonomous decision path is used by the verified reference run (`oasis_autonomous_decision_calls = 0`).

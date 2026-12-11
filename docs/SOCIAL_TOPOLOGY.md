# Social Topology

`DirectedFollowerGraph` uses the exact convention `A -> B` = A follows B. Therefore ordinary posts authored by B are eligible for A's feed. The reverse edge is independent.

`following(A)` returns accounts A subscribes to. `followers(A)` returns accounts subscribing to A. Unknown nodes, self-follow, and duplicate configured edges are rejected.

Baseline feed ranking is deterministic chronological ordering by `(created_tick, post_id)`, newest first. Only posts by followed accounts are eligible. Exposure is logged independently from follower topology so follower, interaction, and exposure graphs remain distinct.

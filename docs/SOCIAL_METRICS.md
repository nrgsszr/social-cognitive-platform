# Social V2 Metric Specification

| Metric | Level | Definition / Formula | Required data | Range / interpretation | N/A condition |
|---|---|---|---|---|---|
| Action validity rate | individual | successful validated actions / proposed actions | action results | [0,1], higher means fewer invalid proposals | no actions |
| Post count | social | number of PostCreatedEvent | events | >=0 | never |
| Reply count | social | number of ReplyCreatedEvent | events | >=0 | never |
| Like count | social | number of PostLikedEvent | events | >=0 | never |
| Repost count | social | number of PostRepostedEvent | events | >=0 | never |
| Quote count | social | number of QuotePostCreatedEvent | events | >=0 | never |
| Interaction rate | social | unique agents producing executed social events / configured population | events + population | [0,1] | empty population |
| Exposure coverage | social | unique agents shown >=1 feed item / configured population | exposure log + population | [0,1] | empty population |
| Reach | social | number of unique exposed agents | exposure log | [0,N] | never |
| Mean cognitive latency | individual | arithmetic mean Pipeline processing milliseconds | cognitive traces | >=0 | no traces |
| LLM call count | individual | sum of recorded calls | cognitive traces | >=0 | never |
| Token usage | individual | prompt + completion tokens | cognitive traces | >=0 | never |
| Attention precision | individual | TP/(TP+FP) against scenario relevance labels | attended IDs + ground truth labels | [0,1] | labels absent -> N/A |
| Valuation accuracy | individual | experiment-defined agreement with reference valuations | valuation outputs + labels | experiment-defined | labels absent -> N/A |

The current deterministic baseline intentionally provides no relevance/valuation ground truth, so those metrics are emitted as `not_applicable` rather than fabricated values. Opinion, consensus, polarization, trust, and belief-change metrics are future interfaces only because V0 has no opinion state.

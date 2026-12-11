# Migration to Social Cognitive Platform V2

| Old Component | Current responsibility | Social-domain problem | V2 change | Status |
|---|---|---|---|---|
| GraphWorldAdapter | physical graph world | movement/speech semantics | OasisSocialEnvironmentAdapter | replaced on Social V2 path |
| GridWorldAdapter | physical grid | positions irrelevant | retained legacy only | deprecated for social experiments |
| MoveAction | movement intent | invalid social semantics | absent from social union | replaced |
| SpeakAction | generic communication | cannot represent platform interactions | CreatePost/Reply/Quote actions | replaced |
| WaitAction | no physical action | name is physical scheduler semantics | NoOpAction | replaced on social path |
| generic SocialEvent | announcement | conflates distinct outcomes | explicit social event hierarchy | expanded |
| undirected topology | proximity/connectivity | follow is asymmetric | DirectedFollowerGraph | replaced |
| Perception | position + neighbors | wrong observation model | SocialPerception + FeedItem | replaced |
| AgentState | position/resources | physical state leaks | SocialAgentState | replaced |
| cooperation observer | speak=cooperation | scientifically invalid | SocialBehaviorObserver | reworked |
| macro cooperation metrics | physical/generic behavior | wrong domain semantics | social_metrics.py | reworked |
| replay | legacy engine records | cannot parse social events | social_replay.py | expanded |
| legacy controller | graph construction | no social environment factory | SocialExperimentController | added |
| legacy engine | 9-phase physical/general kernel | old action union | SocialSimulationEngine | added without weakening legacy contracts |

Legacy graph/grid code remains for backward compatibility and is not used by `configs/social_v2_baseline.yaml`.

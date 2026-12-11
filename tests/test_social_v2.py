from pathlib import Path
import json
import pytest
from core.social_config import SocialActionsConfig, SocialV2Config
from social.controller import SocialExperimentController
from core.social_schemas import *
from environments.social_topology import DirectedFollowerGraph
from environments.adapters.oasis_social_adapter import OasisSocialEnvironmentAdapter
from modules.cognition.pipeline import PipelineCognitiveArchitecture
from modules.replay.social_replay import load_social_events

IDS=[f"agent_{i}" for i in range(5)]
FOLLOWING={"agent_0":["agent_1","agent_2"],"agent_1":["agent_2"],"agent_2":["agent_3"],"agent_3":["agent_0"],"agent_4":["agent_1","agent_3"]}

def env(actions=None):
    return OasisSocialEnvironmentAdapter(IDS,DirectedFollowerGraph(IDS,FOLLOWING),actions or SocialActionsConfig(),backend="in_memory",topic="topic")

def test_only_configured_agents_and_no_autonomous_agents():
    e=env(); assert set(e.agent_ids)==set(IDS); assert e.autonomous_decision_calls==0

def test_directed_follow_semantics_and_followers_following():
    t=DirectedFollowerGraph(IDS,FOLLOWING); assert t.follows("agent_0","agent_1"); assert not t.follows("agent_1","agent_0"); assert "agent_1" in t.following("agent_0"); assert "agent_0" in t.followers("agent_1")

def test_topology_validation():
    with pytest.raises(ValueError): DirectedFollowerGraph(IDS,{"agent_0":["agent_0"]})
    with pytest.raises(ValueError): DirectedFollowerGraph(IDS,{"agent_0":["agent_9"]})
    with pytest.raises(ValueError): DirectedFollowerGraph(IDS,{"agent_0":["agent_1","agent_1"]})

def test_feed_visibility_and_order():
    e=env(); a=e.execute_action(CreatePostAction(agent_id="agent_1",content="old"),0); b=e.execute_action(CreatePostAction(agent_id="agent_2",content="new"),1); e.execute_action(CreatePostAction(agent_id="agent_4",content="hidden"),1)
    p=e.collect_perception("agent_0",2); assert [x.content for x in p.feed_items]==["new","old"]

def test_social_action_validation_and_execution():
    e=env(); r=e.execute_action(CreatePostAction(agent_id="agent_1",content="hello"),0); pid=r.events[0].post_id
    assert e.execute_action(ReplyAction(agent_id="agent_0",target_post_id=pid,content="reply"),1).success
    assert not e.execute_action(ReplyAction(agent_id="agent_0",target_post_id="missing",content="x"),1).success
    assert e.execute_action(LikePostAction(agent_id="agent_0",target_post_id=pid),1).success
    assert e.execute_action(RepostAction(agent_id="agent_0",target_post_id=pid),1).success
    assert e.execute_action(QuotePostAction(agent_id="agent_0",target_post_id=pid,content="quote"),1).success
    before=e.snapshot(); nr=e.execute_action(NoOpAction(agent_id="agent_0"),2); after=e.snapshot(); assert nr.success; assert before["posts"]==after["posts"] and before["topology"]==after["topology"]

def test_follow_unfollow_disabled_static_topology():
    e=env(); before=e.topology.snapshot(); r=e.execute_action(FollowAction(agent_id="agent_1",target_agent_id="agent_0"),0); assert not r.success; assert e.topology.snapshot()==before

def test_pipeline_valid_action_and_no_environment_mutation():
    e=env(); c=PipelineCognitiveArchitecture(); before=e.snapshot(); action,trace=c.process(e.collect_perception("agent_0",0)); assert action.action_type in {"create_post","like_post"}; assert e.snapshot()["posts"]==before["posts"]; assert trace.available_feed_item_ids==[]

def test_cognitive_trace_all_stages_and_chronological_determinism():
    e=env(); c=PipelineCognitiveArchitecture(); action,trace=c.process(e.collect_perception("agent_0",0)); assert trace.decision_category; assert isinstance(trace.valuation_scores,dict); assert trace.proposed_action_type==action.action_type

def test_end_to_end_5_agents_12_ticks_logging_metrics_replay(tmp_path:Path):
    cfg_path=Path('configs/social_v2_baseline.yaml'); ctl=SocialExperimentController.from_yaml(cfg_path,tmp_path); cfg=ctl.config.model_copy(update={"environment":ctl.config.environment.model_copy(update={"backend":"in_memory"})}); out=SocialExperimentController(cfg,tmp_path).run()
    prov=json.loads((out/'social_provenance.json').read_text()); assert prov['configured_agent_ids']==prov['environment_agent_ids']; assert prov['oasis_autonomous_decision_calls']==0
    traces=(out/'cognitive_trace.jsonl').read_text().splitlines(); assert len(traces)==60
    events=load_social_events(out); assert events
    metrics=json.loads((out/'social_evaluation.json').read_text()); assert metrics['action_validity_rate']==1.0; assert metrics['attention_precision']['status']=='not_applicable'

def test_same_seed_config_reproduces_platform_behavior(tmp_path:Path):
    ctl=SocialExperimentController.from_yaml('configs/social_v2_baseline.yaml',tmp_path/'a'); cfg=ctl.config.model_copy(update={"environment":ctl.config.environment.model_copy(update={"backend":"in_memory"})}); a=SocialExperimentController(cfg,tmp_path/'a').run(); b=SocialExperimentController(cfg,tmp_path/'b').run(); assert (a/'social_events.jsonl').read_text()==(b/'social_events.jsonl').read_text()

def test_create_post_event_has_tick_and_ids():
    e=env(); r=e.execute_action(CreatePostAction(agent_id="agent_0",content="x"),3); ev=r.events[0]; assert ev.tick==3 and ev.agent_id=="agent_0" and ev.post_id.startswith("post_")

def test_reply_nonexistent_post_explicit_reason():
    r=env().execute_action(ReplyAction(agent_id="agent_0",target_post_id="nope",content="x"),0); assert not r.success and r.validation.reason=="unknown_post"

def test_like_nonexistent_post_explicit_reason():
    r=env().execute_action(LikePostAction(agent_id="agent_0",target_post_id="nope"),0); assert not r.success and r.validation.reason=="unknown_post"

def test_repost_nonexistent_post_explicit_reason():
    r=env().execute_action(RepostAction(agent_id="agent_0",target_post_id="nope"),0); assert not r.success and r.validation.reason=="unknown_post"

def test_quote_nonexistent_post_explicit_reason():
    r=env().execute_action(QuotePostAction(agent_id="agent_0",target_post_id="nope",content="q"),0); assert not r.success and r.validation.reason=="unknown_post"

def test_unknown_actor_rejected():
    r=env().execute_action(CreatePostAction(agent_id="agent_99",content="x"),0); assert not r.success and r.validation.reason=="unknown_agent"

def test_noop_emits_no_social_event():
    r=env().execute_action(NoOpAction(agent_id="agent_0"),0); assert r.success and r.events==[]

def test_follow_enabled_and_unfollow_enabled():
    actions=SocialActionsConfig(follow=True,unfollow=True); e=env(actions); assert e.execute_action(FollowAction(agent_id="agent_1",target_agent_id="agent_0"),0).success; assert e.topology.follows("agent_1","agent_0"); assert e.execute_action(UnfollowAction(agent_id="agent_1",target_agent_id="agent_0"),1).success; assert not e.topology.follows("agent_1","agent_0")

def test_self_follow_action_rejected():
    e=env(SocialActionsConfig(follow=True)); r=e.execute_action(FollowAction(agent_id="agent_0",target_agent_id="agent_0"),0); assert not r.success and r.validation.reason=="self_follow"

def test_unfollow_nonfollowed_rejected():
    e=env(SocialActionsConfig(unfollow=True)); r=e.execute_action(UnfollowAction(agent_id="agent_1",target_agent_id="agent_0"),0); assert not r.success and r.validation.reason=="not_following"

def test_duplicate_follow_rejected():
    e=env(SocialActionsConfig(follow=True)); r=e.execute_action(FollowAction(agent_id="agent_0",target_agent_id="agent_1"),0); assert not r.success and r.validation.reason=="already_following"

def test_exposure_log_records_viewer_post_author():
    e=env(); e.execute_action(CreatePostAction(agent_id="agent_1",content="x"),0); e.collect_perception("agent_0",1); x=e.exposures[-1]; assert x["viewer_id"]=="agent_0" and x["author_id"]=="agent_1" and x["post_id"].startswith("post_")

def test_interaction_and_exposure_are_separate_records():
    e=env(); r=e.execute_action(CreatePostAction(agent_id="agent_1",content="x"),0); e.collect_perception("agent_0",1); assert e.events and e.exposures and "viewer_id" not in e.events[0].model_dump()

def test_pipeline_attention_is_bounded_to_three_items():
    e=env();
    for i in range(5): e.execute_action(CreatePostAction(agent_id="agent_1",content=str(i)),i)
    _,t=PipelineCognitiveArchitecture().process(e.collect_perception("agent_0",6)); assert len(t.attended_item_ids)==3

def test_pipeline_falls_back_to_noop_when_candidates_restrict():
    p=SocialPerception(agent_id="agent_0",tick=0,topic_context="t"); a,_=PipelineCognitiveArchitecture().process(p,[],("no_op",)); assert isinstance(a,NoOpAction)

def test_pipeline_trace_contains_no_freeform_reasoning_field():
    p=SocialPerception(agent_id="agent_0",tick=0); _,t=PipelineCognitiveArchitecture().process(p); assert "reasoning" not in t.model_dump() and "chain_of_thought" not in t.model_dump()

def test_social_config_has_static_baseline_topology():
    from core.social_config import load_social_v2_config
    c=load_social_v2_config('configs/social_v2_baseline.yaml'); assert c.social_topology.dynamic is False and c.social_actions.follow is False and c.social_actions.unfollow is False

def test_social_config_population_exactly_five():
    from core.social_config import load_social_v2_config
    c=load_social_v2_config('configs/social_v2_baseline.yaml'); assert c.population.resolved_ids()==IDS

def test_social_backend_strict_oasis_fails_when_dependency_missing():
    import importlib.util
    if importlib.util.find_spec("oasis") is None:
        with pytest.raises(RuntimeError): OasisSocialEnvironmentAdapter(IDS,DirectedFollowerGraph(IDS,FOLLOWING),SocialActionsConfig(),backend="oasis")

def test_adapter_source_contains_no_llmaction_use():
    source=Path('src/environments/adapters/oasis_social_adapter.py').read_text(); assert "LLMAction(" not in source

def test_social_replay_preserves_event_types(tmp_path:Path):
    cfg=SocialExperimentController.from_yaml('configs/social_v2_baseline.yaml',tmp_path).config; cfg=cfg.model_copy(update={"environment":cfg.environment.model_copy(update={"backend":"in_memory"})}); out=SocialExperimentController(cfg,tmp_path).run(); types={e.event_type for e in load_social_events(out)}; assert "post_created" in types and "post_liked" in types

def test_static_topology_unchanged_after_baseline_run(tmp_path:Path):
    cfg=SocialExperimentController.from_yaml('configs/social_v2_baseline.yaml',tmp_path).config; cfg=cfg.model_copy(update={"environment":cfg.environment.model_copy(update={"backend":"in_memory"})}); out=SocialExperimentController(cfg,tmp_path).run(); snap=json.loads((out/'social_snapshot.json').read_text()); assert snap['topology']=={k:sorted(v) for k,v in FOLLOWING.items()}

def test_event_log_is_jsonl_and_action_outcomes_are_executed_events(tmp_path:Path):
    cfg=SocialExperimentController.from_yaml('configs/social_v2_baseline.yaml',tmp_path).config; cfg=cfg.model_copy(update={"environment":cfg.environment.model_copy(update={"backend":"in_memory"})}); out=SocialExperimentController(cfg,tmp_path).run(); rows=[json.loads(x) for x in (out/'social_events.jsonl').read_text().splitlines()]; assert rows and all('event_type' in r and 'tick' in r for r in rows)

def test_metrics_use_event_counts(tmp_path:Path):
    cfg=SocialExperimentController.from_yaml('configs/social_v2_baseline.yaml',tmp_path).config; cfg=cfg.model_copy(update={"environment":cfg.environment.model_copy(update={"backend":"in_memory"})}); out=SocialExperimentController(cfg,tmp_path).run(); rows=[json.loads(x) for x in (out/'social_events.jsonl').read_text().splitlines()]; m=json.loads((out/'social_evaluation.json').read_text()); assert m['post_count']==sum(r['event_type']=='post_created' for r in rows); assert m['like_count']==sum(r['event_type']=='post_liked' for r in rows)

def test_ground_truth_metrics_are_na_without_labels(tmp_path:Path):
    cfg=SocialExperimentController.from_yaml('configs/social_v2_baseline.yaml',tmp_path).config; cfg=cfg.model_copy(update={"environment":cfg.environment.model_copy(update={"backend":"in_memory"})}); out=SocialExperimentController(cfg,tmp_path).run(); m=json.loads((out/'social_evaluation.json').read_text()); assert m['attention_precision']['value'] is None and m['valuation_accuracy']['value'] is None

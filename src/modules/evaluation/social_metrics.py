"""Domain-valid Social V2 metrics; label-dependent metrics return N/A."""
from __future__ import annotations
from typing import Any
from core.social_schemas import SocialEvent,CognitiveTrace

def evaluate_social(events:list[SocialEvent], exposures:list[dict[str,Any]], agent_ids:list[str], traces:list[CognitiveTrace], invalid_actions:int)->dict[str,Any]:
    counts={k:0 for k in ["post_created","reply_created","post_liked","post_reposted","quote_post_created","follow_created","follow_removed"]}
    for e in events: counts[e.event_type]+=1
    total_actions=len(traces); valid=total_actions-invalid_actions
    interacting={e.agent_id for e in events}
    exposed={x["viewer_id"] for x in exposures}
    return {
      "action_validity_rate": valid/total_actions if total_actions else None,
      "post_count":counts["post_created"],"reply_count":counts["reply_created"],"like_count":counts["post_liked"],"repost_count":counts["post_reposted"],"quote_count":counts["quote_post_created"],
      "interaction_rate": len(interacting)/len(agent_ids) if agent_ids else None,
      "exposure_coverage": len(exposed)/len(agent_ids) if agent_ids else None,
      "reach_unique_agents":len(exposed),
      "attention_precision":{"value":None,"status":"not_applicable","requires":"scenario relevance labels"},
      "valuation_accuracy":{"value":None,"status":"not_applicable","requires":"reference valuation labels"},
      "mean_cognitive_latency_ms":sum(t.latency_ms for t in traces)/len(traces) if traces else None,
      "llm_call_count":sum(t.llm_call_count for t in traces),"token_usage":sum(t.prompt_tokens+t.completion_tokens for t in traces),
    }

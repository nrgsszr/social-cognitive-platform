"""Inspectable deterministic Pipeline cognitive architecture."""
from __future__ import annotations
import time
from core.social_schemas import *
class PipelineCognitiveArchitecture:
    def perceive(self, perception:SocialPerception)->SocialPerception: return perception
    def attend(self, perception:SocialPerception)->list[FeedItem]: return perception.feed_items[:3]
    def valuate(self, attended:list[FeedItem])->dict[str,float]:
        return {x.post_id: float(1+x.like_count+x.reply_count+x.repost_count) for x in attended}
    def decide(self, agent_id:str, perception:SocialPerception, attended:list[FeedItem], values:dict[str,float], candidates:tuple[str,...])->SocialAction:
        # Simple transparent baseline: seed discussion if feed empty; otherwise like highest-valued unseen item.
        if not attended and "create_post" in candidates:return CreatePostAction(agent_id=agent_id,content=f"Regarding '{perception.topic_context}', I support discussing practical trade-offs.")
        if attended and "like_post" in candidates:
            best=max(attended,key=lambda x:(values[x.post_id],x.created_tick,x.post_id))
            return LikePostAction(agent_id=agent_id,target_post_id=best.post_id)
        return NoOpAction(agent_id=agent_id)
    def act(self, action:SocialAction)->SocialAction:return action
    def process(self, perception:SocialPerception, memories:list[str]|None=None, candidates:tuple[str,...]|None=None)->tuple[SocialAction,CognitiveTrace]:
        start=time.perf_counter(); p=self.perceive(perception); a=self.attend(p); v=self.valuate(a); allowed=candidates or ("create_post","like_post","no_op"); action=self.act(self.decide(p.agent_id,p,a,v,allowed))
        trace=CognitiveTrace(agent_id=p.agent_id,tick=p.tick,available_feed_item_ids=[x.post_id for x in p.feed_items],attended_item_ids=[x.post_id for x in a],valuation_scores=v,decision_category=action.action_type,proposed_action_type=action.action_type,latency_ms=(time.perf_counter()-start)*1000)
        return action,trace

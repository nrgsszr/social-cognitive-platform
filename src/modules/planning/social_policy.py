"""Planning port for Social V2. Generates admissible candidates; it never mutates the world."""
from __future__ import annotations
from core.social_config import SocialActionsConfig
from core.social_schemas import SocialPerception
class SocialActionPlanner:
    def __init__(self, actions:SocialActionsConfig): self._actions=actions
    def candidates(self, agent_id:str, perception:SocialPerception, memories:list[str], tick:int)->tuple[str,...]:
        ordered=("create_post","reply","like_post","repost","quote_post","follow","unfollow","no_op")
        return tuple(x for x in ordered if self._actions.enabled(x))

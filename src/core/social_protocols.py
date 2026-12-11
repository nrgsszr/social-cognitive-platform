"""Ports used by Social Cognitive Platform V2."""
from __future__ import annotations
from typing import Protocol, runtime_checkable
from core.social_schemas import SocialAction, SocialActionResult, SocialPerception

@runtime_checkable
class SocialMemoryEngine(Protocol):
    def retrieve(self, agent_id:str, perception:SocialPerception, tick:int)->list[str]: ...
    def store(self, agent_id:str, perception:SocialPerception, action:SocialAction, result:SocialActionResult, tick:int)->None: ...

@runtime_checkable
class SocialPlanningEngine(Protocol):
    def candidates(self, agent_id:str, perception:SocialPerception, memories:list[str], tick:int)->tuple[str,...]: ...

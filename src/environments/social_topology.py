"""Directed follower topology: A -> B means A follows B."""
from __future__ import annotations
class DirectedFollowerGraph:
    def __init__(self, agent_ids:list[str], following:dict[str,list[str]]):
        self._ids=tuple(agent_ids); known=set(agent_ids); self._following={a:set() for a in agent_ids}
        unknown=set(following)-known
        if unknown: raise ValueError(f"unknown topology nodes: {sorted(unknown)}")
        for a,targets in following.items():
            if len(targets)!=len(set(targets)): raise ValueError(f"duplicate follow edge for {a}")
            for b in targets:
                if b not in known: raise ValueError(f"unknown target agent: {b}")
                if a==b: raise ValueError("self-follow is forbidden")
                self._following[a].add(b)
    @property
    def agent_ids(self)->tuple[str,...]: return self._ids
    def following(self,a:str)->set[str]: return set(self._following[a])
    def followers(self,a:str)->set[str]: return {x for x,ys in self._following.items() if a in ys}
    def follows(self,a:str,b:str)->bool: return b in self._following[a]
    def add_follow(self,a:str,b:str)->None:
        if a==b: raise ValueError("self-follow is forbidden")
        self._following[a].add(b)
    def remove_follow(self,a:str,b:str)->None:
        if b not in self._following[a]: raise ValueError(f"{a} does not follow {b}")
        self._following[a].remove(b)
    def snapshot(self)->dict[str,list[str]]: return {a:sorted(v) for a,v in self._following.items()}

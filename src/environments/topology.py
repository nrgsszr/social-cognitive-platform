"""Concrete topology families (CONTRACTS.md §19, ARCHITECTURE.md §5.9).

Randomized families consume draws from the supplied ``agent_initialization_rng``
stream only. Complete and ring-lattice consume zero draws. Default agent
placement is **not** this module's responsibility and must not hitchhike here.
"""

from __future__ import annotations

import random
from typing import Sequence

from core.config import TopologyParams
from core.schemas import AdjacencyList


def _empty_adjacency(agent_ids: Sequence[str]) -> AdjacencyList:
    return {agent_id: [] for agent_id in agent_ids}


def _finalize(adj: AdjacencyList) -> AdjacencyList:
    """Sort neighbor lists ascending; return a fresh dict (deterministic)."""
    return {agent_id: sorted(neighbors) for agent_id, neighbors in adj.items()}


def _add_undirected(adj: AdjacencyList, a: str, b: str) -> None:
    if a == b:
        return
    if b not in adj[a]:
        adj[a].append(b)
    if a not in adj[b]:
        adj[b].append(a)


def _ring_lattice_edges(
    agent_ids: Sequence[str],
    k: int,
) -> AdjacencyList:
    """Each node connected to ``k/2`` neighbors on each side (no self-loops)."""
    n = len(agent_ids)
    adj = _empty_adjacency(agent_ids)
    if n < 2:
        return adj
    half = k // 2
    for i, agent_id in enumerate(agent_ids):
        for d in range(1, half + 1):
            j = (i + d) % n
            _add_undirected(adj, agent_id, agent_ids[j])
    return adj


class CompleteGraphTopology:
    """Every pair of agents is adjacent. Consumes zero RNG draws."""

    def __init__(
        self,
        agent_ids: Sequence[str],
        rng: random.Random,
        params: TopologyParams,
    ) -> None:
        del rng, params  # complete graph is deterministic and parameter-free
        ids = list(agent_ids)
        adj = _empty_adjacency(ids)
        for i, a in enumerate(ids):
            for b in ids[i + 1 :]:
                _add_undirected(adj, a, b)
        self._adjacency = _finalize(adj)

    def get_adjacency_list(self) -> AdjacencyList:
        return {k: list(v) for k, v in self._adjacency.items()}


class RingLatticeTopology:
    """Ring lattice with ``ring_k`` even degree. Consumes zero RNG draws."""

    def __init__(
        self,
        agent_ids: Sequence[str],
        rng: random.Random,
        params: TopologyParams,
    ) -> None:
        del rng
        ids = list(agent_ids)
        self._adjacency = _finalize(_ring_lattice_edges(ids, params.ring_k))

    def get_adjacency_list(self) -> AdjacencyList:
        return {k: list(v) for k, v in self._adjacency.items()}


class ErdosRenyiTopology:
    """Undirected G(N, p). Edge decisions drawn from ``agent_initialization_rng``."""

    def __init__(
        self,
        agent_ids: Sequence[str],
        rng: random.Random,
        params: TopologyParams,
    ) -> None:
        ids = list(agent_ids)
        p = params.erdos_renyi_p
        adj = _empty_adjacency(ids)
        for i, a in enumerate(ids):
            for b in ids[i + 1 :]:
                if rng.random() < p:
                    _add_undirected(adj, a, b)
        self._adjacency = _finalize(adj)

    def get_adjacency_list(self) -> AdjacencyList:
        return {k: list(v) for k, v in self._adjacency.items()}


class SmallWorldTopology:
    """Watts–Strogatz small world from ring ``small_world_k`` + rewiring ``p``."""

    def __init__(
        self,
        agent_ids: Sequence[str],
        rng: random.Random,
        params: TopologyParams,
    ) -> None:
        ids = list(agent_ids)
        n = len(ids)
        k = params.small_world_k
        p = params.small_world_p
        adj = _ring_lattice_edges(ids, k)
        if n < 2:
            self._adjacency = _finalize(adj)
            return

        half = k // 2
        # Rewire each lattice edge (i, i+d) once, walking nodes in order.
        for i, source in enumerate(ids):
            for d in range(1, half + 1):
                j = (i + d) % n
                target = ids[j]
                if rng.random() >= p:
                    continue
                # Remove undirected lattice edge, then attach a new random target.
                if target in adj[source]:
                    adj[source].remove(target)
                if source in adj[target]:
                    adj[target].remove(source)
                candidates = [
                    other
                    for other in ids
                    if other != source and other not in adj[source]
                ]
                if not candidates:
                    # Restore original edge if no rewiring target exists.
                    _add_undirected(adj, source, target)
                    continue
                new_target = rng.choice(candidates)
                _add_undirected(adj, source, new_target)

        self._adjacency = _finalize(adj)

    def get_adjacency_list(self) -> AdjacencyList:
        return {k: list(v) for k, v in self._adjacency.items()}


TOPOLOGY_BY_NAME: dict[str, type] = {
    "complete": CompleteGraphTopology,
    "ring_lattice": RingLatticeTopology,
    "erdos_renyi": ErdosRenyiTopology,
    "small_world": SmallWorldTopology,
}

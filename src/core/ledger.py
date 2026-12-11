"""Pure RNG stream ledger (ARCHITECTURE.md §10, CONTRACTS.md §0.10).

Derivation is a pure function of ``(run_seed, stream_name)``. It must not
consult memory type, policy type, topology, population size, or placement.
No ``random.random()`` is used during seed derivation.
"""

from __future__ import annotations

import hashlib
import random
from typing import Final

from core.schemas import PARENT_RNG_STREAM_NAMES, ParentRngStreamName

# Documented child names (ARCHITECTURE.md §10.3). Not parent keys in manifests.
_REGISTERED_CHILD_STREAM_NAMES: Final[frozenset[str]] = frozenset(
    {
        "agent_initialization_rng:placement",
    }
)

_REGISTERED_STREAM_NAMES: Final[frozenset[str]] = frozenset(PARENT_RNG_STREAM_NAMES) | (
    _REGISTERED_CHILD_STREAM_NAMES
)


class UnknownStreamError(ValueError):
    """Raised when ``derive`` / ``derive_stream_seed`` receives an unregistered name."""


def derive_stream_seed(run_seed: int, stream_name: str) -> int:
    """Return a deterministic integer seed for ``(run_seed, stream_name)``.

    Uses SHA-256 over a canonical UTF-8 payload. Does not call ``random``.
    """
    _require_registered(stream_name)
    payload = f"{run_seed}:{stream_name}".encode("utf-8")
    digest = hashlib.sha256(payload).digest()
    # 63-bit positive int so ``random.Random`` accepts it portably.
    return int.from_bytes(digest[:8], byteorder="big") & 0x7FFF_FFFF_FFFF_FFFF


def derive(run_seed: int, name: str) -> random.Random:
    """Construct a ``random.Random`` bound to the derived seed for ``name``.

    ``name`` must be a registered parent stream or a documented child name.
    """
    return random.Random(derive_stream_seed(run_seed, name))


def derive_all(run_seed: int) -> dict[str, int]:
    """Derive integer seeds for all four parent streams (manifest key set)."""
    return {name: derive_stream_seed(run_seed, name) for name in PARENT_RNG_STREAM_NAMES}


def registered_stream_names() -> frozenset[str]:
    """Return the closed set of names accepted by ``derive`` / ``derive_stream_seed``."""
    return _REGISTERED_STREAM_NAMES


def _require_registered(stream_name: str) -> None:
    if stream_name not in _REGISTERED_STREAM_NAMES:
        raise UnknownStreamError(
            f"unknown RNG stream name {stream_name!r}; "
            f"registered={sorted(_REGISTERED_STREAM_NAMES)}"
        )


# Re-export parent type for callers that type-check stream keys.
__all__ = [
    "UnknownStreamError",
    "ParentRngStreamName",
    "derive",
    "derive_all",
    "derive_stream_seed",
    "registered_stream_names",
]

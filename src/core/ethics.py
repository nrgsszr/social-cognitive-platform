"""Ethics audit gate — procedural safeguard, not an automated bias detector.

This module enforces a human sign-off workflow when demographic persona
attributes are present. It does **not** detect, score, or mitigate bias.
Sole writer of ``ethics_audit.json`` (ARTIFACT_OWNERSHIP.md).
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from core.config import ExperimentConfig
from core.schemas import SCHEMA_VERSION, EthicsAuditRecord


class EthicsAuditRequiredError(RuntimeError):
    """Raised when a run requires ethics audit approval that is missing."""


class EthicsAuditGate:
    """Procedural ethics gate for demographic persona attributes.

    This is a procedural safeguard (manual approval hook), **not** an
    automated bias detector.
    """

    def __init__(
        self,
        experiment_config: ExperimentConfig,
        artifact_dir: str | Path | None = None,
    ) -> None:
        self._config = experiment_config
        self._artifact_dir = Path(artifact_dir) if artifact_dir is not None else None

    @property
    def experiment_config(self) -> ExperimentConfig:
        return self._config

    @property
    def ethics_audit_path(self) -> Path | None:
        if self._artifact_dir is None:
            return None
        return self._artifact_dir / "ethics_audit.json"

    def check(self) -> None:
        """Reject the run when demographic attributes lack audit approval."""
        attrs = self._config.demographic_persona_attributes
        if attrs and not self._config.ethics_audit_approved:
            raise EthicsAuditRequiredError(
                "demographic_persona_attributes is non-empty but "
                "ethics_audit_approved is not True; record_audit_approval "
                "is required before the run may start"
            )

    def record_audit_approval(
        self,
        experiment_id: str,
        approver: str,
        notes: str,
    ) -> None:
        """Manual sign-off: update approval state and write ``ethics_audit.json``.

        Updates in-memory ``ExperimentConfig`` ethics fields via ``model_copy``
        (configs remain frozen models). Sole writer of the ethics artifact.
        """
        if experiment_id != self._config.experiment_id:
            raise ValueError(
                f"experiment_id {experiment_id!r} does not match gate config "
                f"{self._config.experiment_id!r}"
            )
        if self._artifact_dir is None:
            raise ValueError(
                "artifact_dir is required before record_audit_approval can write "
                "ethics_audit.json"
            )

        approved_at_utc = _utc_stamp()
        ethics_audit_reference = f"ethics:{experiment_id}:{approved_at_utc}"
        self._config = self._config.model_copy(
            update={
                "ethics_audit_approved": True,
                "ethics_audit_reference": ethics_audit_reference,
            }
        )

        record = EthicsAuditRecord(
            schema_version=SCHEMA_VERSION,
            experiment_id=experiment_id,
            approver=approver,
            notes=notes,
            approved_at_utc=approved_at_utc,
            ethics_audit_reference=ethics_audit_reference,
            demographic_persona_attributes=list(
                self._config.demographic_persona_attributes
            ),
        )
        self._artifact_dir.mkdir(parents=True, exist_ok=True)
        path = self._artifact_dir / "ethics_audit.json"
        path.write_text(
            json.dumps(record.model_dump(mode="json"), indent=2, ensure_ascii=False)
            + "\n",
            encoding="utf-8",
        )


def check_ethics_audit(experiment_config: ExperimentConfig) -> None:
    """Functional form of the ethics gate check (controller uses this in Phase 8)."""
    EthicsAuditGate(experiment_config).check()


def _utc_stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


__all__ = [
    "EthicsAuditGate",
    "EthicsAuditRequiredError",
    "check_ethics_audit",
]

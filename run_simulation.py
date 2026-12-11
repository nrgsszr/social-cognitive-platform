#!/usr/bin/env python3
"""CLI entry point for the laboratory (Phase 8).

Thin client of ``ExperimentController``. Resolves YAML paths, forwards ethics
controls, and sets the process exit code. Contains no adapter physics, RNG, or
9-phase logic (ARCHITECTURE.md §3.C / MODULE_DEPENDENCIES.md).
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from core.controller import EthicsAuditRequiredError, ExperimentController

_REPO_ROOT = Path(__file__).resolve().parent
_DEFAULT_SIM = _REPO_ROOT / "configs" / "default_simulation.yaml"
_DEFAULT_EXP = _REPO_ROOT / "configs" / "default_experiment.yaml"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Run a discrete-tick multi-agent simulation via ExperimentController. "
            "Defaults are the development smoke profile (5 agents, 10 ticks), "
            "not the scientific MVP population."
        )
    )
    parser.add_argument(
        "--simulation-config",
        type=Path,
        default=_DEFAULT_SIM,
        help=f"path to SimulationConfig YAML (default: {_DEFAULT_SIM})",
    )
    parser.add_argument(
        "--experiment-config",
        type=Path,
        default=_DEFAULT_EXP,
        help=f"path to ExperimentConfig YAML (default: {_DEFAULT_EXP})",
    )
    parser.add_argument(
        "--runs-root",
        type=Path,
        default=None,
        help="override runs directory root (default: SimulationConfig.logging.log_dir)",
    )
    parser.add_argument(
        "--ethics-approver",
        type=str,
        default=None,
        help="human approver id when demographic persona attributes require audit",
    )
    parser.add_argument(
        "--ethics-notes",
        type=str,
        default="",
        help="notes recorded with --ethics-approver into ethics_audit.json",
    )
    parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="enable INFO logging",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.INFO if args.verbose else logging.WARNING,
        format="%(levelname)s %(name)s: %(message)s",
    )

    controller = ExperimentController.from_yaml(
        args.simulation_config,
        args.experiment_config,
        runs_root=args.runs_root,
        repo_root=_REPO_ROOT,
        ethics_approver=args.ethics_approver,
        ethics_notes=args.ethics_notes or None,
    )
    try:
        run_dirs = controller.run()
    except EthicsAuditRequiredError as exc:
        print(f"ethics gate refused run: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:  # noqa: BLE001 — CLI boundary
        print(f"simulation failed: {exc}", file=sys.stderr)
        return 1

    for run_dir in run_dirs:
        print(f"run complete: {run_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

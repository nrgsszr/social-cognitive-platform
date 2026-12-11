"""Evaluate all four architectures against identical saved decision contexts."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from core.social_config import load_social_v2_config
from modules.evaluation.cognitive_probes import evaluate_probes
from modules.planning.cognitive_decision import RuleBasedDecisionComponents


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default="configs/social_cognitive_fixed.yaml")
    parser.add_argument("--probes", default="data/cognitive_decision_probes.jsonl")
    parser.add_argument("--output", default="runs/cognitive_probes")
    args = parser.parse_args()
    print(
        evaluate_probes(
            load_social_v2_config(args.config),
            args.probes,
            args.output,
            RuleBasedDecisionComponents(),
        )
    )


if __name__ == "__main__":
    main()

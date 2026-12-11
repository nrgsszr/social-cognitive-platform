"""Run fixed architectures and dynamic selection on paired seeds."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from core.social_config import load_social_v2_config
from social.benchmark import run_comparison


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default="configs/social_cognitive_dynamic.yaml")
    parser.add_argument("--output", default="runs/cognitive_comparison")
    args = parser.parse_args()
    print(run_comparison(load_social_v2_config(args.config), args.output))


if __name__ == "__main__":
    main()

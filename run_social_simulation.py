from __future__ import annotations
import argparse
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))
from social.controller import SocialExperimentController
def main():
    p=argparse.ArgumentParser(); p.add_argument("--config",default="configs/social_v2_baseline.yaml"); p.add_argument("--runs-root",default="runs/social_v2"); a=p.parse_args(); out=SocialExperimentController.from_yaml(a.config,a.runs_root).run(); print(out)
if __name__=="__main__":main()

from __future__ import annotations
import json
from pathlib import Path
from core.social_schemas import SocialEvent
from pydantic import TypeAdapter
_EVENT=TypeAdapter(SocialEvent)
def load_social_events(run_dir:str|Path)->list[SocialEvent]:
    p=Path(run_dir)/"social_events.jsonl"
    return [_EVENT.validate_python(json.loads(x)) for x in p.read_text().splitlines() if x.strip()]
def load_social_snapshot(run_dir:str|Path)->dict:
    return json.loads((Path(run_dir)/"social_snapshot.json").read_text())

"""Loads the per-client configuration. One client = one config folder. No rules live in code."""
import json
import os
from pathlib import Path

CONFIG = Path(os.environ.get("AGENCY_CONFIG_DIR", Path(__file__).resolve().parent / "config"))


def _load(name):
    return json.loads((CONFIG / name).read_text(encoding="utf-8"))


REGIONS = {k: v for k, v in _load("regions.json").items() if not k.startswith("_")}
AGENCY = _load("agency.json")
COMPLIANCE = _load("compliance_rules.json")
LANGUAGE = _load("language_flags.json")
SIGNALS = _load("hiring_signals.json")["templates"]
TEMP = _load("temp.json")
SECRET = os.environ.get("AGENCY_SECRET", "demo-only-secret-change-for-a-client-instance")
DEMO_PASSWORD = os.environ.get("AGENCY_DEMO_PASSWORD", "demo1234")

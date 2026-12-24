import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CFG = json.loads((ROOT / "config/experiment.json").read_text(encoding="utf-8-sig"))
ALGORITHMS = ("fixed", "threshold", "madqn", "qmix", "mappo")
SCENARIOS = ("S1", "S2", "S3")
PLANS = ("side", "balanced", "main")

def aggregate(samples):
    rows = []
    for junction in CFG["junctions"]:
        records = [r for r in samples if r["junction"] == junction["name"]]
        count = len(records)
        vehicles = sum(r["vehicles"] for r in records)
        rows.append({
            "junction": junction["name"], "queue": sum(r["queue"] for r in records) / count,
            "main_queue": sum(r["main_queue"] for r in records) / count,
            "side_queue": sum(r["side_queue"] for r in records) / count,
            "wait": sum(r["wait_total"] for r in records) / max(1, vehicles),
            "speed": sum(r["speed_total"] for r in records) / max(1, vehicles),
            "occupancy": sum(r["occupancy"] for r in records) / count,
            "vehicles": vehicles, "samples": count, "plan": records[-1]["plan"]
        })
    return rows

def env(name, default=None):
    return os.environ.get(name, default)

def load_env():
    path = ROOT / ".env"
    if path.exists():
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            if "=" in line and not line.startswith("#"):
                name, value = line.split("=", 1)
                os.environ.setdefault(name.strip(), value.strip())


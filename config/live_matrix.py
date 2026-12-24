"""Run paired fixed/threshold trials on a running Docker stack, grouped by scenario."""
import argparse
import csv
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import UUID

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from traffic_common import ROOT, CFG, SCENARIOS


def run_trial(trial):
    scenario, seed, algorithm = trial
    command = [sys.executable, "-m", "producer.live", "--scenario", scenario,
               "--seed", str(seed), "--algorithm", algorithm, "--duration", str(CFG["duration"])]
    result = subprocess.run(command, cwd=ROOT, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if result.returncode:
        raise RuntimeError(f"{trial} failed: {result.stdout[-1200:]}")
    run_id = next(line.split()[1] for line in result.stdout.splitlines() if line.startswith("Run "))
    print(scenario, seed, algorithm, run_id, flush=True)
    return scenario, seed, algorithm, UUID(run_id).hex


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--workers", type=int, default=6, choices=range(1, 7))
    args = parser.parse_args()
    results = ROOT / "results"
    results.mkdir(exist_ok=True)
    output = results / "live_runs.csv"
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        completed = []
        for scenario in SCENARIOS:
            trials = [(scenario, seed, algorithm) for seed in CFG["seeds"]
                      for algorithm in ("fixed", "threshold")]
            print(f"Starting {scenario} ({len(trials)} runs)", flush=True)
            completed.extend(pool.map(run_trial, trials))
        with output.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.writer(stream)
            writer.writerow(["scenario", "seed", "algorithm", "run_id"])
            writer.writerows(completed)
    print(f"Saved {output}", flush=True)


if __name__ == "__main__":
    main()

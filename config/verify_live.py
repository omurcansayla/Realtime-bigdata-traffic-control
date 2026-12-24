"""Verify a completed live experiment and export measurements without displaying credentials."""
import argparse
import base64
import csv
import re
import json
import os
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from traffic_common import ROOT, CFG, SCENARIOS, load_env
from clickhouse.client import query

def rows(sql):
    return [json.loads(line) for line in query(sql + " FORMAT JSONEachRow").splitlines()]

def grafana_get(path):
    username = os.environ.get("GRAFANA_ADMIN_USER", "admin")
    password = os.environ["GRAFANA_ADMIN_PASSWORD"]
    auth = base64.b64encode(f"{username}:{password}".encode()).decode()
    request = urllib.request.Request(
        f"http://127.0.0.1:{os.environ.get('GRAFANA_PORT', '3000')}{path}",
        headers={"Authorization": f"Basic {auth}"})
    with urllib.request.urlopen(request, timeout=15) as response:
        return json.load(response)

def validate_run(run_id, seconds=None):
    if not re.fullmatch(r"[0-9a-f]{32}", run_id):
        raise ValueError("Invalid run ID")
    summaries = rows(f"SELECT * FROM run_summaries FINAL WHERE run_id = '{run_id}'")
    if not summaries:
        raise ValueError(f"Run {run_id} has no completion record")
    summary = summaries[0]
    condition = f" WHERE run_id = '{run_id}'"
    windows = rows("SELECT junction, count() AS windows, max(window_end) AS end, sum(samples) AS samples, "
                   "round(avg(records_per_second),2) AS processing_records_s "
                   "FROM traffic_metrics FINAL" + condition + " GROUP BY junction ORDER BY junction")
    latency = rows("SELECT count() AS command_records, round(avg(latency_ms),2) AS mean_ms, "
                   "round(quantileExact(0.95)(latency_ms),2) AS p95_ms, max(latency_ms) AS max_ms, "
                   "countIf(previous_plan != selected_plan) AS changed_decisions FROM control_events FINAL" + condition)[0]
    applications = rows("SELECT count() AS applied_changes, round(avgOrNull(application_latency_ms),2) AS mean_ms, "
                        "maxOrNull(application_latency_ms) AS max_ms FROM plan_applications FINAL" + condition)[0]
    if not windows:
        raise ValueError(f"No metrics found for {run_id}")
    if seconds is None:
        seconds = max(row["end"] for row in windows)
    if seconds <= 0:
        raise ValueError("Expected duration must be positive")
    size = CFG["window"]
    expected = (seconds + size - 1) // size
    names = {junction["name"] for junction in CFG["junctions"]}
    expected_samples = {(name, min(start + size, seconds)): min(size, seconds - start)
                        for name in names for start in range(0, seconds, size)}
    actual_samples = {(r["junction"], r["window_end"]): r["samples"] for r in rows(
        "SELECT junction,window_end,samples FROM traffic_metrics FINAL" + condition)}
    decisions = {(r["junction"], r["window_end"]) for r in rows(
        "SELECT junction,window_end FROM control_events FINAL" + condition)}
    continuity = (actual_samples == expected_samples and decisions == expected_samples.keys()
                  and latency["command_records"] == len(expected_samples))
    # A Spark batch can include several runs. Count the measured rate once per batch.
    speed = rows("SELECT round(avg(rate),2) AS mean_batch_records_s FROM "
                 "(SELECT processed_at_ms, max(records_per_second) AS rate FROM traffic_metrics FINAL"
                 + condition + " GROUP BY processed_at_ms)")[0]
    return dict(summary=summary, windows=windows, expected_windows=expected, continuity=continuity,
                command_latency=latency, plan_applications=applications, spark=speed)


def check_dashboard():

    dashboard = grafana_get("/api/dashboards/uid/traffic-control")["dashboard"]
    health = grafana_get("/api/datasources/uid/traffic-clickhouse/health")
    checks = []
    for panel in dashboard["panels"]:
        for target in panel.get("targets", []):
            try:
                found = rows(target["rawSql"])
                checks.append(dict(panel=panel["title"], rows=len(found), ok=True))
            except Exception as exc:
                checks.append(dict(panel=panel["title"], ok=False, error=str(exc)))
    return dict(title=dashboard["title"], datasource_status=health.get("status"), panels=checks)


def export_comparison(runs, folder):
    """Compare the same seeds and traffic inputs against the local reference."""
    with (folder / "runs.csv").open(encoding="utf-8-sig") as stream:
        reference = {(r["scenario"], r["algorithm"], int(r["seed"])): r for r in csv.DictReader(stream)}
    output = []
    for run in runs:
        summary = run["summary"]
        key = (summary["scenario"], summary["algorithm"], summary["seed"])
        baseline = reference[key]
        observed = sum(w["samples"] for w in run["windows"])
        latency = run["command_latency"]
        actual = run["plan_applications"]
        if summary["scheduled"] != int(baseline["scheduled"]):
            raise ValueError(f"Different trip demand in {key}")
        output.append(dict(scenario=key[0], algorithm=key[1], seed=key[2], run_id=summary["run_id"],
                           received_samples=observed, expected_samples=(CFG["duration"]+CFG["drain"])*len(CFG["junctions"]),
                           continuity=run["continuity"], arrived=summary["arrived"], unfinished=summary["unfinished"],
                           wait_s=summary["wait"], queue=summary["queue"], travel_s=summary["travel_time"],
                           throughput=summary["throughput"], speed=summary["speed"], stops=summary["stops"],
                           wait_delta_local_s=round(summary["wait"]-float(baseline["wait"]),6),
                           queue_delta_local=round(summary["queue"]-float(baseline["queue"]),6),
                           mean_response_ms=latency["mean_ms"], p95_response_ms=latency["p95_ms"],
                           max_response_ms=latency["max_ms"], applied_changes=actual["applied_changes"],
                           mean_application_ms=actual["mean_ms"], spark_batch_records_s=run["spark"]["mean_batch_records_s"]))
    with (folder / "live_comparison.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream,fieldnames=output[0])
        writer.writeheader()
        writer.writerows(output)


def system_stats(runs):
    # IDs have been validated as hex UUIDs. Count a command message once per window.
    ids = ",".join("'" + run["summary"]["run_id"] + "'" for run in runs)
    selected = f" WHERE run_id IN ({ids})"
    latency = rows("SELECT count() AS decision_windows, round(avg(ms),2) AS mean_ms, "
                   "quantileExact(0.95)(ms) AS p95_ms, max(ms) AS max_ms, "
                   "min(start_ms) AS start_ms, max(finish_ms) AS finish_ms FROM "
                   "(SELECT run_id,window_end,max(latency_ms) AS ms,min(emitted_at_ms) AS start_ms,"
                   "max(received_at_ms) AS finish_ms FROM control_events FINAL" + selected +
                   " GROUP BY run_id,window_end)")[0]
    rate = rows("SELECT count() AS batches, round(avg(rate),2) AS avg_processing_records_s, "
                "sum(records) AS records FROM (SELECT processed_at_ms, max(records_per_second) AS rate, "
                "sum(samples) AS records FROM traffic_metrics FINAL" + selected + " GROUP BY processed_at_ms)")[0]
    elapsed = (latency.pop("finish_ms") - latency.pop("start_ms"))/1000
    rate["elapsed_s"] = elapsed
    rate["end_to_end_records_s"] = round(rate["records"]/elapsed,2) if elapsed>0 else None
    changes = rows("SELECT count() AS applied_changes,round(avgOrNull(application_latency_ms),2) AS mean_ms,"
                   "maxOrNull(application_latency_ms) AS max_ms FROM plan_applications FINAL" + selected)[0]
    return dict(command_latency=latency, spark=rate, plan_applications=changes)


def main():
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--run-id")
    group.add_argument("--matrix", action="store_true")
    parser.add_argument("--seconds", type=int, help="Expected simulation length including drain")
    args = parser.parse_args()
    load_env()
    folder = ROOT / "results"
    folder.mkdir(exist_ok=True)
    if args.matrix:
        with (folder / "live_runs.csv").open(encoding="utf-8-sig") as stream:
            manifest = list(csv.DictReader(stream))
        wanted = {(scenario, seed, algorithm) for scenario in SCENARIOS
                  for seed in CFG["seeds"] for algorithm in ("fixed", "threshold")}
        actual = {(r["scenario"], int(r["seed"]), r["algorithm"]) for r in manifest}
        if actual != wanted or len(manifest) != len(wanted):
            raise ValueError("Incomplete or duplicate trial matrix")
        runs = []
        for item in manifest:
            run = validate_run(item["run_id"], CFG["duration"] + CFG["drain"])
            summary = run["summary"]
            if any(str(summary[k]) != item[k] for k in ("scenario", "algorithm", "seed")):
                raise ValueError(f"Manifest mismatch for {item['run_id']}")
            runs.append(run)
        result = {"runs": runs, "system": system_stats(runs)}
        path = folder / "live_matrix.json"
    else:
        if args.run_id:
            run_id = args.run_id
        else:
            latest = rows("SELECT run_id FROM traffic_metrics FINAL WHERE run_id IN "
                          "(SELECT run_id FROM run_summaries FINAL) ORDER BY processed_at_ms DESC LIMIT 1")
            if not latest:
                raise SystemExit("No completed live experiments.")
            run_id = latest[0]["run_id"]
        result = validate_run(run_id, args.seconds)
        runs = [result]
        path = folder / "live_validation.json"
    result["grafana"] = check_dashboard()
    for run in runs:
        info = run["summary"]
        print(info["scenario"], info["algorithm"], info["seed"], info["run_id"],
              "continuous:", run["continuity"], "mean (ms):", run["command_latency"]["mean_ms"])
    dashboard = result["grafana"]
    print("Grafana:", dashboard["datasource_status"], "Panels:", len(dashboard["panels"]))
    if (not all(run["continuity"] for run in runs) or dashboard["datasource_status"] != "OK"
            or not dashboard["panels"] or not all(check["ok"] for check in dashboard["panels"])):
        raise SystemExit("Some live validation checks require attention.")
    if args.matrix:
        export_comparison(runs, folder)
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Saved {path}")


if __name__ == "__main__":
    main()

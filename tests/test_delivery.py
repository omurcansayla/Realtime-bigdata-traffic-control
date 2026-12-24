"""Verify the submitted experiment files without Docker, SUMO or internet access."""
import csv
import json
import unittest
from itertools import product
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "results"


def read_csv(name):
    with (RESULTS / name).open(encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


class DeliveryChecks(unittest.TestCase):
    def setUp(self):
        self.cfg = json.loads((ROOT / "config/experiment.json").read_text(encoding="utf-8-sig"))
        self.local = read_csv("runs.csv")
        self.matrix = json.loads((RESULTS / "live_matrix.json").read_text(encoding="utf-8"))

    def test_local_trials(self):
        keys = {(r["scenario"], r["algorithm"], int(r["seed"])) for r in self.local}
        self.assertEqual(len(keys), len(self.local))
        self.assertEqual(keys, set(product(["S1","S2","S3"], ["fixed","threshold","madqn","qmix","mappo"], self.cfg["seeds"])))
        for r in self.local:
            self.assertEqual(r["scheduled"], r["arrived"])
            self.assertEqual(int(r["teleports"]), 0)

    def test_live_pairs(self):
        baseline = {(r["scenario"], r["algorithm"], int(r["seed"])): r for r in self.local
                    if r["algorithm"] in ("fixed", "threshold")}
        live = read_csv("live_comparison.csv")
        self.assertEqual(len(live), len(baseline))
        self.assertEqual(len(set(r["run_id"] for r in live)), len(live))
        for row in live:
            local = baseline.pop((row["scenario"], row["algorithm"], int(row["seed"])))
            self.assertAlmostEqual(float(row["wait_s"]), float(local["wait"]), places=5)
            self.assertAlmostEqual(float(row["queue"]), float(local["queue"]), places=5)
            self.assertEqual(int(row["arrived"]), int(local["arrived"]))
            self.assertEqual(row["received_samples"], row["expected_samples"])
            self.assertEqual(row["continuity"], "True")
        self.assertFalse(baseline)

    def test_stream_evidence(self):
        runs = self.matrix["runs"]
        self.assertEqual({r["summary"]["run_id"] for r in runs},{r["run_id"] for r in read_csv("live_runs.csv")})
        duration = self.cfg["duration"] + self.cfg["drain"]
        windows = (duration + self.cfg["window"] - 1) // self.cfg["window"]
        junctions = {j["name"] for j in self.cfg["junctions"]}
        for r in runs:
            self.assertTrue(r["continuity"])
            self.assertEqual({j["junction"] for j in r["windows"]}, junctions)
            for j in r["windows"]:
                self.assertEqual((j["windows"], j["samples"]), (windows, duration))
            self.assertEqual(r["command_latency"]["command_records"], windows * len(junctions))
        stats = self.matrix["system"]
        self.assertEqual(stats["spark"]["records"], len(runs)*duration*len(junctions))
        self.assertEqual(stats["command_latency"]["decision_windows"], len(runs)*windows)
        self.assertEqual(stats["plan_applications"]["applied_changes"], sum(r["plan_applications"]["applied_changes"] for r in runs))

    def test_threshold_timing(self):
        from decision_service.policies import policy_for
        choose = policy_for("threshold")

        def plans(t, gap):
            return choose([{"main_queue": max(x, 0), "side_queue": max(-x, 0)}
                           for x in (gap, 0, -gap)], t)

        self.assertEqual(plans(30, 12), [1, 1, 1])
        self.assertEqual(plans(60, 12), [2, 1, 0])
        self.assertEqual(plans(90, 5), [2, 1, 0])
        self.assertEqual(plans(120, 5), [2, 1, 0])
        self.assertEqual(plans(150, 5), [1, 1, 1])
        self.assertEqual(plans(180, 12), [1, 1, 1])
        self.assertEqual(plans(210, 8), [1, 1, 1])
        self.assertEqual(plans(240, 12), [1, 1, 1])
        self.assertEqual(plans(270, 12), [2, 1, 0])
        self.assertEqual(plans(300, 8), [2, 1, 0])

    def test_window_integrity(self):
        from unittest.mock import patch
        from config.verify_live import validate_run
        names = [j["name"] for j in self.cfg["junctions"]]
        size = self.cfg["window"]
        duration = size + 5
        samples = [dict(junction=name, window_end=end, samples=count)
                   for name in names for end, count in [(size, size), (duration, 5)]]
        commands = [dict(junction=r["junction"], window_end=r["window_end"]) for r in samples]
        totals = [dict(junction=name, windows=2, end=duration, samples=duration) for name in names]

        def check():
            answers = [[{}], totals, [{"command_records": len(commands)}], [{}], samples, commands, [{}]]
            with patch("config.verify_live.rows", side_effect=answers):
                return validate_run("a" * 32, duration)["continuity"]

        self.assertTrue(check())
        # The aggregate is still correct when one sample moves to the wrong window.
        samples[0]["samples"] -= 1
        samples[1]["samples"] += 1
        self.assertFalse(check())
        samples[0]["samples"] += 1
        samples[1]["samples"] -= 1
        commands[-1] = commands[0]
        self.assertFalse(check())

    def test_docker_demo(self):
        demo = json.loads((RESULTS / "docker_validation.json").read_text(encoding="utf-8"))
        summary = demo["summary"]
        self.assertNotIn(summary["run_id"], {r["summary"]["run_id"] for r in self.matrix["runs"]})
        self.assertEqual((summary["scenario"], summary["algorithm"], summary["seed"]), ("S2", "threshold", 42))
        self.assertEqual(summary["scheduled"], 350)
        self.assertEqual(summary["arrived"], summary["scheduled"])
        self.assertEqual(summary["teleports"], 0)
        self.assertTrue(demo["continuity"])
        self.assertEqual({w["junction"] for w in demo["windows"]}, {j["name"] for j in self.cfg["junctions"]})
        for window in demo["windows"]:
            self.assertEqual((window["end"], window["windows"], window["samples"]), (900, 30, 900))
        self.assertEqual(demo["command_latency"]["command_records"], 90)
        self.assertEqual(demo["plan_applications"]["applied_changes"], 6)
        self.assertEqual(demo["grafana"]["datasource_status"], "OK")
        self.assertEqual(len(demo["grafana"]["panels"]), 10)
        self.assertTrue(all(p["ok"] and p["rows"] > 0 for p in demo["grafana"]["panels"]))

    def test_panels(self):
        config = json.loads((ROOT / "grafana/dashboards/traffic.json").read_text(encoding="utf-8-sig"))
        checked = self.matrix["grafana"]["panels"]
        self.assertEqual([p["title"] for p in config["panels"]], [p["panel"] for p in checked])
        self.assertTrue(all(p["ok"] for p in checked))


if __name__ == "__main__":
    unittest.main()


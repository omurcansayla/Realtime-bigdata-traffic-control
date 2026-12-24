import argparse
import csv
from pathlib import Path
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from traffic_common import ALGORITHMS, SCENARIOS, CFG, ROOT
from producer.simulation import Simulation
from decision_service.policies import policy_for

def run():
    parser = argparse.ArgumentParser()
    parser.add_argument("--duration",type=int,default=CFG["duration"])
    args = parser.parse_args()
    out = ROOT/"results"
    out.mkdir(exist_ok=True)
    with (out/"runs.csv").open("w",newline="") as file:
        writer = None
        for scenario in SCENARIOS:
            for seed in CFG["seeds"]:
                for algorithm in ALGORITHMS:
                    policy = policy_for(algorithm)
                    sim = Simulation(scenario,seed,args.duration)
                    actions = [1]*3
                    done = False
                    while not done:
                        rows, _, done = sim.advance(actions)
                        actions = policy(rows,sim.time)
                    result = dict(scenario=scenario,seed=seed,algorithm=algorithm,**sim.finish())
                    if writer is None:
                        writer = csv.DictWriter(file,fieldnames=result)
                        writer.writeheader()
                    writer.writerow(result)
                    file.flush()
                    print(result,flush=True)
    df = pd.read_csv(out/"runs.csv")
    summary = df.groupby(["scenario","algorithm"]).agg({c:["mean","std"] for c in df.columns if c not in ("scenario","seed","algorithm")})
    summary.to_csv(out/"comparison.csv")
    for column in ["wait","queue","travel_time","throughput","speed","stops","co2_kg"]:
        table = df.groupby(["scenario","algorithm"])[column].mean().unstack()
        ax = table.plot(kind="bar",figsize=(10,5),rot=0,title=column)
        ax.set_ylabel(column)
        ax.figure.tight_layout()
        ax.figure.savefig(out/f"{column}.png",dpi=150)
        plt.close(ax.figure)
    means = df.groupby(["scenario","algorithm"]).mean(numeric_only=True)
    improvements = []
    for (scenario,algorithm),row in means.iterrows():
        base = means.loc[(scenario,"fixed")]
        improvements.append(dict(scenario=scenario,algorithm=algorithm,
                                 wait_improvement_pct=100*(base.wait-row.wait)/max(base.wait,1e-9),
                                 queue_improvement_pct=100*(base.queue-row.queue)/max(base.queue,1e-9)))
    pd.DataFrame(improvements).to_csv(out/"improvement.csv",index=False)

if __name__ == "__main__":
    run()


import argparse
import csv
import random
import numpy as np
import torch
from traffic_common import CFG, ROOT, SCENARIOS
from producer.simulation import Simulation
from decision_service.policies import observation, rewards
from decision_service.rl import make_model, N, D

def train(algorithm, episodes, duration):
    random.seed(100)
    np.random.seed(100)
    torch.manual_seed(100)
    torch.set_num_threads(1)
    model = make_model(algorithm)
    history = []
    for episode in range(episodes):
        scenario = SCENARIOS[episode % len(SCENARIOS)]
        s = Simulation(scenario,1000+episode,duration)
        state = np.zeros((N,D),dtype=np.float32)
        rollout = []
        score = 0
        done = False
        while not done:
            if algorithm == "mappo":
                action, log_prob, value = model.act(state,True)
            else:
                action = model.act(state,max(.1,1-episode/max(1,episodes-1)))
            rows, _, done = s.advance(action)
            following = observation(rows)
            reward = rewards(rows)
            score += float(reward.mean())
            if algorithm == "mappo":
                rollout.append((state,action,log_prob,value,float(reward.mean()),done))
            else:
                model.learn((state,action,reward,following,done))
            state = following
        if rollout:
            model.learn(rollout)
        metrics = s.finish()
        history.append(dict(algorithm=algorithm,episode=episode+1,scenario=scenario,seed=1000+episode,reward=score,wait=metrics["wait"],queue=metrics["queue"]))
        print(history[-1],flush=True)
    (ROOT/"models").mkdir(exist_ok=True)
    torch.save(model.state_dict(), ROOT/"models"/f"{algorithm}.pt")
    with (ROOT/"models"/f"{algorithm}_training.csv").open("w",newline="") as file:
        writer = csv.DictWriter(file,fieldnames=history[0])
        writer.writeheader()
        writer.writerows(history)

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--episodes",type=int,default=18)
    parser.add_argument("--duration",type=int,default=CFG["duration"])
    parser.add_argument("--algorithm",choices=["all","madqn","qmix","mappo"],default="all")
    args = parser.parse_args()
    for algorithm in ("madqn","qmix","mappo") if args.algorithm == "all" else (args.algorithm,):
        train(algorithm,args.episodes,args.duration)


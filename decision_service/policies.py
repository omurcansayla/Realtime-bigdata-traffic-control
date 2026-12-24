import numpy as np
from traffic_common import CFG

def observation(rows):
    return np.array([[r["main_queue"]/30, r["side_queue"]/30, r["queue"]/50,
                      r["wait"]/120, r["speed"]/20, r["occupancy"]/100,
                      *[float(r["plan"] == i) for i in range(3)]] for r in rows], dtype=np.float32)

def rewards(rows):
    return np.array([-(r["queue"]/20+r["wait"]/60) for r in rows], dtype=np.float32)

class Threshold:
    def __init__(self):
        self.actions = [1]*3
        self.pending = [1]*3
        self.count = [0]*3
        self.changed = [-1000]*3

    def choose(self, rows, time):
        settings = CFG["threshold"]
        for i,r in enumerate(rows):
            difference = r["main_queue"] - r["side_queue"]
            current = self.actions[i]
            desired = current
            if difference >= settings["high"]:
                desired = 2
            elif difference <= -settings["high"]:
                desired = 0
            elif abs(difference) <= settings["low"]:
                desired = 1
            if desired != self.pending[i]:
                self.pending[i], self.count[i] = desired, 1
            else:
                self.count[i] += 1
            if self.count[i] >= settings["windows"] and time-self.changed[i] >= settings["min_interval"] and desired != current:
                self.actions[i], self.changed[i] = desired, time
        return list(self.actions)

def policy_for(algorithm):
    if algorithm == "fixed":
        return lambda rows, time: [1]*3
    if algorithm == "threshold":
        return Threshold().choose
    from decision_service.rl import load_policy
    return load_policy(algorithm)


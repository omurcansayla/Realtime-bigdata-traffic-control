import os
import time
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
import numpy as np
import sumolib
import traci.constants as tc
try:
    import libsumo as traci
except ImportError:
    if os.environ.get("TRAFFIC_REQUIRE_LIBSUMO") == "1":
        raise
    import traci
from traffic_common import CFG, ROOT, aggregate
from sumo_network.scenarios import create_route

class Simulation:
    def __init__(self, scenario, seed, duration=None, telemetry=False):
        self.scenario = scenario
        self.seed = seed
        self.duration = duration or CFG["duration"]
        self.end = self.duration + CFG["drain"]
        self.tmp = tempfile.TemporaryDirectory()
        directory = Path(self.tmp.name)
        route = create_route(scenario, seed, directory, self.duration)
        self.tripfile = directory / "trips.xml"
        self.scheduled = len(ET.parse(route).getroot().findall("vehicle"))
        traci.start([sumolib.checkBinary("sumo"), "-n", str(ROOT / CFG["network"]), "-r", str(route),
                     "--seed", str(seed), "--end", str(self.end), "--tripinfo-output", str(self.tripfile),
                     "--tripinfo-output.write-unfinished", "true", "--device.emissions.probability", "1",
                     "--no-step-log", "true", "--duration-log.disable", "true", "--no-warnings", "true"])
        self.telemetry = telemetry
        self.applied = []
        self.vehicle_samples = []
        self.time = 0
        self.plans = [1] * 3
        self.last_phases = []
        self.main_phases = []
        self.lanes = []
        self.teleports = 0
        self.samples = []
        self.closed = False
        self.finished = False
        self.vars = [tc.LAST_STEP_VEHICLE_NUMBER, tc.LAST_STEP_VEHICLE_HALTING_NUMBER,
                     tc.LAST_STEP_MEAN_SPEED, tc.LAST_STEP_OCCUPANCY, tc.VAR_WAITING_TIME]
        for junction in CFG["junctions"]:
            tls = junction["id"]
            links = traci.trafficlight.getControlledLinks(tls)
            lanes = sorted(set(traci.trafficlight.getControlledLanes(tls)))
            main = [lane for lane in lanes if lane.startswith(junction["main"] + "_")]
            for lane in lanes:
                traci.lane.subscribe(lane, self.vars)
            self.lanes.append((lanes, main))
            self.last_phases.append(traci.trafficlight.getPhase(tls))
            logic = traci.trafficlight.getAllProgramLogics(tls)[0]
            scores = [sum(bool(group) and group[0][0] in main and phase.state[i] in "gG"
                          for i, group in enumerate(links)) for phase in logic.phases]
            self.main_phases.append(int(np.argmax(scores)))

    def sample(self, index):
        lanes, main = self.lanes[index]
        data = {lane: traci.lane.getSubscriptionResults(lane) for lane in lanes}
        vehicles = sum(d[tc.LAST_STEP_VEHICLE_NUMBER] for d in data.values())
        queue = sum(d[tc.LAST_STEP_VEHICLE_HALTING_NUMBER] for d in data.values())
        main_queue = sum(data[l][tc.LAST_STEP_VEHICLE_HALTING_NUMBER] for l in main)
        return dict(junction=CFG["junctions"][index]["name"], queue=queue, main_queue=main_queue,
                    side_queue=queue-main_queue, vehicles=vehicles,
                    wait_total=sum(d[tc.VAR_WAITING_TIME] for d in data.values()),
                    speed_total=sum(max(0, d[tc.LAST_STEP_MEAN_SPEED]) * d[tc.LAST_STEP_VEHICLE_NUMBER] for d in data.values()),
                    occupancy=sum(d[tc.LAST_STEP_OCCUPANCY] for d in data.values()) / len(lanes),
                    plan=self.plans[index], time=self.time)

    def advance(self, actions):
        window = []
        self.applied = []
        self.vehicle_samples = []
        for _ in range(min(CFG["window"], self.end-self.time)):
            if self.scenario == "S3" and self.time == CFG["peak_start"]:
                traci.lane.setDisallowed(CFG["closure_lane"], ["passenger"])
                self.closed = True
            if self.closed and self.time == CFG["peak_end"]:
                traci.lane.setAllowed(CFG["closure_lane"], ["passenger"])
                self.closed = False
            traci.simulationStep()
            self.time += 1
            self.teleports += traci.simulation.getStartingTeleportNumber()
            for i, junction in enumerate(CFG["junctions"]):
                tls = junction["id"]
                phase = traci.trafficlight.getPhase(tls)
                if phase != self.last_phases[i]:
                    state = traci.trafficlight.getRedYellowGreenState(tls)
                    if "g" in state.lower() and "y" not in state.lower():
                        main_seconds = CFG["green_seconds"][int(actions[i])]
                        seconds = main_seconds if phase == self.main_phases[i] else 84-main_seconds
                        traci.trafficlight.setPhaseDuration(tls, seconds)
                        if self.plans[i] != int(actions[i]):
                            self.applied.append((i, int(actions[i]), self.time, int(time.time()*1000)))
                            self.plans[i] = int(actions[i])
                    self.last_phases[i] = phase
                window.append(self.sample(i))
                if self.telemetry:
                    for lane in self.lanes[i][0]:
                        for vehicle in traci.lane.getLastStepVehicleIDs(lane):
                            self.vehicle_samples.append(dict(time=self.time,junction=junction["name"],vehicle=vehicle,
                                lane=lane,speed=traci.vehicle.getSpeed(vehicle),wait=traci.vehicle.getWaitingTime(vehicle)))
        self.samples.extend(window)
        rows = aggregate(window)
        return rows, window, self.time >= self.end

    def finish(self):
        if not self.finished:
            traci.close()
            self.finished = True
        trips = list(ET.parse(self.tripfile).getroot().iter("tripinfo"))
        arrived = [t for t in trips if float(t.get("arrival")) >= 0]
        mean = lambda key: sum(float(t.get(key, 0)) for t in arrived)/max(1, len(arrived))
        result = dict(arrived=len(arrived), departed=len(trips), unfinished=self.scheduled-len(arrived), scheduled=self.scheduled, undeparted=self.scheduled-len(trips),
                      wait=mean("waitingTime"), travel_time=mean("duration"), stops=mean("waitingCount"),
                      time_loss=mean("timeLoss"), speed=sum(float(t.get("routeLength")) for t in arrived)/max(1,sum(float(t.get("duration")) for t in arrived)),
                      throughput=len(arrived)*3600/self.end, teleports=self.teleports,
                      queue=sum(r["queue"] for r in self.samples)/max(1,len(self.samples)),
                      co2_kg=sum(float(e.get("CO2_abs",0)) for t in trips for e in t.findall("emissions"))/1e6)
        self.tmp.cleanup()
        return result


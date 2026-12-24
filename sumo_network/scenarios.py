import random
import xml.etree.ElementTree as ET
import sumolib
from traffic_common import CFG, ROOT

def create_route(scenario, seed, directory, duration=None):
    duration = duration or CFG["duration"]
    directory.mkdir(parents=True, exist_ok=True)
    net = sumolib.net.readNet(str(ROOT / CFG["network"]))
    root = ET.Element("routes")
    ET.SubElement(root, "vType", id="car", vClass="passenger", emissionClass="HBEFA3/PC_G_EU4")
    trips = []
    for index, od in enumerate(CFG["demand"]):
        route, _ = net.getShortestPath(net.getEdge(od["from"]), net.getEdge(od["to"]), vClass="passenger")
        if not route:
            raise ValueError(f"Unreachable demand: {od}")
        ET.SubElement(root, "route", id=f"r{index}", edges=" ".join(e.getID() for e in route))
        rng = random.Random(seed * 101 + index)
        for second in range(duration):
            rate = od["rate"]
            if scenario == "S2" and index == 0 and CFG["peak_start"] <= second < CFG["peak_end"]:
                rate *= CFG["peak_multiplier"]
            # One Bernoulli trial per lane per second enables paired seeds.
            for lane in range(3):
                if rng.random() < rate / 10800:
                    trips.append((second + lane / 3, index))
    for i, (depart, index) in enumerate(sorted(trips)):
        ET.SubElement(root, "vehicle", id=f"v{i}", type="car", route=f"r{index}",
                      depart=f"{depart:.2f}", departLane="best", departSpeed="max")
    path = directory / f"{scenario}_{seed}.rou.xml"
    ET.indent(root)
    ET.ElementTree(root).write(path, encoding="utf-8", xml_declaration=True)
    return path

if __name__ == "__main__":
    from traffic_common import SCENARIOS
    for scenario in SCENARIOS:
        for seed in CFG["seeds"]:
            print(create_route(scenario, seed, ROOT / "sumo_network/scenarios"))


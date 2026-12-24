import argparse
import json
import time
import uuid
from kafka import KafkaConsumer, KafkaProducer
from traffic_common import ALGORITHMS, SCENARIOS, CFG, ROOT, env, load_env
from producer.simulation import Simulation
from clickhouse.client import init_schema, insert

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--scenario",choices=SCENARIOS,default="S2")
    parser.add_argument("--algorithm",choices=ALGORITHMS,default="threshold")
    parser.add_argument("--seed",type=int,default=42)
    parser.add_argument("--duration",type=int,default=CFG["duration"])
    args = parser.parse_args()
    if args.duration <= 0 or not 0 <= args.seed <= 2147483647:
        parser.error("Use a positive duration and a seed in 0..2147483647.")
    load_env()
    init_schema(ROOT/"clickhouse/schema.sql")
    server = env("KAFKA_BOOTSTRAP","127.0.0.1:"+env("KAFKA_HOST_PORT","9092"))
    run_id = uuid.uuid4().hex
    common = dict(run_id=run_id,scenario=args.scenario,algorithm=args.algorithm,seed=args.seed)
    producer = KafkaProducer(bootstrap_servers=server,value_serializer=lambda x:json.dumps(x).encode())
    consumer = KafkaConsumer("traffic.commands",bootstrap_servers=server,group_id="run-"+run_id,
                             auto_offset_reset="earliest",value_deserializer=lambda v:json.loads(v))
    sim = Simulation(args.scenario,args.seed,args.duration,telemetry=True)
    actions = [1]*3
    pending = {}
    done = False
    print("Run",run_id,flush=True)
    try:
        while not done:
            rows,samples,done = sim.advance(actions)
            applied = []
            for i,plan,sim_time,applied_at in sim.applied:
                request = pending.pop(i,None)
                if request and request["selected_plan"]==plan:
                    applied.append(dict(**request,applied_at_ms=applied_at,applied_sim_time=sim_time,
                                        application_latency_ms=applied_at-request["emitted_at_ms"]))
            insert("plan_applications",applied)
            emitted = int(time.time()*1000)
            producer.send("traffic.raw",key=run_id.encode(),value=dict(**common,window_end=sim.time,
                          emitted_at_ms=emitted,samples=samples,vehicle_samples=sim.vehicle_samples)).get(timeout=30)
            deadline = time.monotonic()+180
            command = None
            while time.monotonic()<deadline and command is None:
                for records in consumer.poll(timeout_ms=1000).values():
                    for record in records:
                        value = record.value
                        if value["run_id"]==run_id and value["window_end"]==sim.time:
                            command = value
                            break
            if command is None:
                raise TimeoutError(f"No decision for {run_id} at {sim.time}s")
            received = int(time.time()*1000)
            actions = command["actions"]
            insert("control_events",[dict(**common,window_end=sim.time,junction=row["junction"],
                 previous_plan=row["plan"],selected_plan=actions[i],emitted_at_ms=emitted,
                 decided_at_ms=command["decided_at_ms"],received_at_ms=received,latency_ms=received-emitted)
                 for i,row in enumerate(rows)])
            for i,row in enumerate(rows):
                if actions[i]==row["plan"]:
                    pending.pop(i,None)
                elif i not in pending or pending[i]["selected_plan"] != actions[i]:
                    pending[i] = dict(**common,window_end=sim.time,junction=row["junction"],
                                      selected_plan=actions[i],emitted_at_ms=emitted)
            print(f"t={sim.time}s actions={actions} latency={received-emitted}ms",flush=True)
        summary = sim.finish()
        insert("run_summaries",[dict(**common,**summary)])
        print(summary,flush=True)
    finally:
        if not sim.finished:
            sim.finish()
        producer.close()
        consumer.close()

if __name__ == "__main__":
    main()


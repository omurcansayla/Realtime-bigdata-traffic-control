import json
import time
from kafka import KafkaConsumer, KafkaProducer
from traffic_common import env
from decision_service.policies import policy_for

def main():
    server = env("KAFKA_BOOTSTRAP","127.0.0.1:9092")
    consumer = KafkaConsumer("traffic.metrics",bootstrap_servers=server,group_id="traffic-decision-v1",
                             auto_offset_reset="earliest",enable_auto_commit=False,
                             value_deserializer=lambda v: json.loads(v))
    producer = KafkaProducer(bootstrap_servers=server,value_serializer=lambda x:json.dumps(x).encode())
    policies = {}
    last = {}
    for message in consumer:
        payload = message.value
        run_id = payload["run_id"]
        end = payload["window_end"]
        key = (run_id,end)
        if key not in last:
            if run_id not in policies:
                policies[run_id] = policy_for(payload["algorithm"])
            actions = policies[run_id](payload["rows"],end)
            last[key] = dict(run_id=run_id,window_end=end,actions=actions,decided_at_ms=int(time.time()*1000))
        producer.send("traffic.commands",key=run_id.encode(),value=last[key]).get(timeout=30)
        consumer.commit()
        print(run_id,end,last[key]["actions"],flush=True)

if __name__ == "__main__":
    main()


import json
import os
import sys
import time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
from pyspark.sql import SparkSession, functions as F
from clickhouse.client import init_schema, insert
from traffic_common import ROOT

KAFKA = os.environ.get("KAFKA_BOOTSTRAP","kafka:19092")
spark = SparkSession.builder.appName("TrafficWindowAnalysis").getOrCreate()
spark.sparkContext.setLogLevel("WARN")
init_schema(ROOT/"clickhouse/schema.sql")
schema = """run_id STRING, scenario STRING, algorithm STRING, seed INT, window_end INT, emitted_at_ms LONG,
samples ARRAY<STRUCT<junction:STRING,queue:INT,main_queue:INT,side_queue:INT,vehicles:INT,wait_total:DOUBLE,speed_total:DOUBLE,occupancy:DOUBLE,plan:INT,time:INT>>"""
source = (spark.readStream.format("kafka").option("kafka.bootstrap.servers",KAFKA)
          .option("subscribe","traffic.raw").option("startingOffsets","earliest").load())
parsed = source.select(F.from_json(F.col("value").cast("string"),schema).alias("m")).select("m.*")

def process(batch, batch_id):
    start = time.monotonic()
    expanded = batch.select("run_id","scenario","algorithm","seed","window_end","emitted_at_ms",F.explode("samples").alias("r"))
    grouped = expanded.groupBy("run_id","scenario","algorithm","seed","window_end","emitted_at_ms","r.junction").agg(
        F.avg("r.queue").alias("queue"),F.avg("r.main_queue").alias("main_queue"),
        F.avg("r.side_queue").alias("side_queue"),
        (F.sum("r.wait_total")/F.greatest(F.lit(1),F.sum("r.vehicles"))).alias("wait"),
        (F.sum("r.speed_total")/F.greatest(F.lit(1),F.sum("r.vehicles"))).alias("speed"),
        F.avg("r.occupancy").alias("occupancy"),F.sum("r.vehicles").alias("vehicles"),
        F.count("*").alias("samples"),F.max_by("r.plan","r.time").alias("plan"))
    rows = [r.asDict() for r in grouped.collect()]
    if not rows:
        return
    now = int(time.time()*1000)
    rate = sum(r["samples"] for r in rows)/max(.001,time.monotonic()-start)
    windows = {}
    for row in rows:
        row.update(processed_at_ms=now,records_per_second=rate)
        key = (row["run_id"],row["window_end"])
        windows.setdefault(key,[]).append(row)
    insert("traffic_metrics",rows)
    messages = []
    for (run_id,window_end),records in windows.items():
        records.sort(key=lambda r:r["junction"])
        messages.append((run_id,json.dumps({"run_id":run_id,"window_end":window_end,
                                            "algorithm":records[0]["algorithm"],"rows":records})))
    (spark.createDataFrame(messages,["key","value"]).write.format("kafka")
        .option("kafka.bootstrap.servers",KAFKA).option("topic","traffic.metrics").save())

query = (parsed.writeStream.foreachBatch(process).option("checkpointLocation",os.environ.get("CHECKPOINT","/tmp/traffic-checkpoint"))
         .trigger(processingTime="1 second").start())
query.awaitTermination()


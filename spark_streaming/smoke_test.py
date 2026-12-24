from pyspark.sql import SparkSession

spark = SparkSession.builder.appName("traffic-infrastructure-smoke").getOrCreate()
try:
    assert spark.range(10).count() == 10
    print("Spark worker smoke test passed.")
finally:
    spark.stop()

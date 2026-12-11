"""Optional Spark job for the full-size batch: airport x month delay aggregation straight from Postgres.

Run:  docker compose --profile spark run --rm spark-job     (or `make spark`)
Writes analytics.spark_airport_month. The result matches the SQL/pandas marts and shows how the
heavy aggregation scales out when the flight table no longer fits a single-node Python process.
"""
import os

from pyspark.sql import SparkSession
from pyspark.sql import functions as F

host, port = os.environ.get("WAREHOUSE_HOST", "postgres"), os.environ.get("WAREHOUSE_PORT", "5432")
db, user, pw = os.environ["WAREHOUSE_DB"], os.environ["WAREHOUSE_USER"], os.environ["WAREHOUSE_PASSWORD"]
url = f"jdbc:postgresql://{host}:{port}/{db}"
props = {"user": user, "password": pw, "driver": "org.postgresql.Driver"}

spark = SparkSession.builder.appName("airport-month-delays").getOrCreate()

# partitioned JDBC read on the unique flight_id for parallelism
bounds = spark.read.jdbc(url, "(select min(flight_id) lo, max(flight_id) hi from mart.fact_flight) b", properties=props).first()
fact = spark.read.jdbc(
    url, "mart.fact_flight", column="flight_id", lowerBound=bounds.lo, upperBound=bounds.hi,
    numPartitions=8, properties=props,
)
dates = spark.read.jdbc(url, "mart.dim_date", properties=props).select("date_key", "month_start")

agg = (
    fact.where((F.col("is_cancelled") == 0) & (F.col("is_diverted") == 0))
    .join(dates, "date_key")
    .groupBy("origin_airport_key", "month_start")
    .agg(
        F.count("*").alias("flights"),
        F.avg("departure_delay_min").alias("avg_dep_delay_min"),
        F.avg((F.col("departure_delay_min") > 15).cast("int")).alias("delayed_share"),
        F.expr("percentile_approx(departure_delay_min, 0.9)").alias("p90_dep_delay_min"),
    )
)
agg.write.jdbc(url, "analytics.spark_airport_month", mode="overwrite", properties=props)
print("rows:", agg.count())
spark.stop()

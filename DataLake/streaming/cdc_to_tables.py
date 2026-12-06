"""Parse raw CDC events from bronze.cdc_events into typed per-table Delta tables.

Reads the raw event table as a stream and, per micro-batch, extracts the
Debezium `payload.after` document of each source table into an append-only
typed table bronze.cdc_<table> (schema inferred per batch, merged on drift).
Deletes retain the before-image with `_cdc_deleted=true`; Bronze stays event history.

Run on the Spark master:  make stream_cdc_tables
"""
import os

from pyspark.sql import SparkSession
from cdc_batches import process_batch as apply_batch

MINIO_ENDPOINT = os.getenv("MINIO_ENDPOINT", "minio:9000")
MINIO_ACCESS_KEY = os.getenv("MINIO_LAKE_USER") or os.getenv("MINIO_ACCESS_KEY")
MINIO_SECRET_KEY = os.getenv("MINIO_LAKE_PASSWORD") or os.getenv("MINIO_SECRET_KEY")
if not MINIO_ACCESS_KEY or not MINIO_SECRET_KEY:
    raise SystemExit("Set MINIO_LAKE_USER and MINIO_LAKE_PASSWORD before streaming CDC")

spark = (
    SparkSession.builder.appName("cdc_to_tables")
    .config(
        "spark.sql.catalog.spark_catalog",
        "org.apache.spark.sql.delta.catalog.DeltaCatalog",
    )
    .config("spark.sql.extensions", "io.delta.sql.DeltaSparkSessionExtension")
    .config("spark.hadoop.fs.s3a.endpoint", f"http://{MINIO_ENDPOINT}")
    .config("spark.hadoop.fs.s3a.access.key", MINIO_ACCESS_KEY)
    .config("spark.hadoop.fs.s3a.secret.key", MINIO_SECRET_KEY)
    .config("spark.hadoop.fs.s3a.path.style.access", "true")
    .config("spark.hadoop.fs.s3a.impl", "org.apache.hadoop.fs.s3a.S3AFileSystem")
    .config(
        "spark.hadoop.fs.s3a.aws.credentials.provider",
        "org.apache.hadoop.fs.s3a.SimpleAWSCredentialsProvider",
    )
    .config("spark.sql.warehouse.dir", "s3a://lakehouse/")
    .config("hive.metastore.uris", "thrift://hive-metastore:9083")
    .config("spark.sql.catalogImplementation", "hive")
    .enableHiveSupport()
    .getOrCreate()
)


def process_batch(batch_df, batch_id):
    apply_batch(spark, batch_df, batch_id)

query = (
    spark.readStream.table("bronze.cdc_events")
    .writeStream.foreachBatch(process_batch)
    .option("checkpointLocation", "s3a://lakehouse/checkpoints/cdc_to_tables")
    .start()
)

query.awaitTermination()

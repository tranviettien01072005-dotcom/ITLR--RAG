"""Typed Bronze change events; replay-safe control flow without starting Spark on import."""
import hashlib
import json
import logging
import re

LOG = logging.getLogger(__name__)
_META = {"_cdc_event_id": "STRING", "_cdc_op": "STRING", "_cdc_deleted": "BOOLEAN"}


def parse_events(rows):
    """Keep delete before-images; deduplicate repeated events within the same microbatch."""
    tables = {}
    for row in rows:
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", row.table_name or ""):
            raise ValueError("Invalid CDC table identifier")
        if row.value is None:  # Kafka compaction tombstone follows the captured delete.
            continue
        payload = json.loads(row.value).get("payload") or {}
        operation = payload.get("op")
        record = payload.get("before") if operation == "d" else payload.get("after")
        if not isinstance(record, dict):
            raise ValueError("CDC event has no row image")
        event_id = hashlib.sha256(
            f"{row.key}|{row.event_timestamp}|{row.value}".encode("utf-8")).hexdigest()
        tables.setdefault(row.table_name, {})[event_id] = {
            **record, "_cdc_event_id": event_id, "_cdc_op": operation or "r",
            "_cdc_deleted": operation == "d",
        }
    return {table: list(records.values()) for table, records in tables.items()}


def process_batch(spark, batch_df, batch_id):
    # Existing Bronze input is a bounded microbatch, not a full source-table snapshot.
    groups = parse_events(batch_df.select("table_name", "value", "key", "event_timestamp").collect())
    for table, records in groups.items():
        # JSON inference accepts nullable source columns; Python-dict inference fails
        # when every row in a microbatch has None for the same optional column.
        after = spark.read.json(spark.sparkContext.parallelize([json.dumps(row) for row in records]))
        target = f"bronze.cdc_{table}"
        if not spark.catalog.tableExists(target):
            after.write.format("delta").mode("append").option("mergeSchema", "true").saveAsTable(target)
            continue
        columns = set(spark.table(target).columns)
        for name, kind in _META.items():
            if name not in columns:
                spark.sql(f"ALTER TABLE {target} ADD COLUMNS ({name} {kind})")
        spark.conf.set("spark.databricks.delta.schema.autoMerge.enabled", "true")
        view = f"_cdc_retry_{table}"
        after.createOrReplaceTempView(view)
        try:
            spark.sql(f"MERGE INTO {target} t USING {view} s "
                      "ON t._cdc_event_id = s._cdc_event_id WHEN NOT MATCHED THEN INSERT *")
        finally:
            spark.catalog.dropTempView(view)
    LOG.info("Applied CDC microbatch %s (%d tables)", batch_id, len(groups))

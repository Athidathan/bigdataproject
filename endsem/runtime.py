"""Local Spark session and atomic single-file Parquet interchange for Windows."""

import os
import sys
import uuid
from pathlib import Path
import pyarrow.parquet as pq
from pyspark.sql import SparkSession


def session():
    os.environ["PYSPARK_PYTHON"] = sys.executable
    os.environ["PYSPARK_DRIVER_PYTHON"] = sys.executable
    os.environ.setdefault("SPARK_LOCAL_IP", "127.0.0.1")
    if os.environ.get("JAVA_HOME"):
        os.environ["PATH"] = (
            str(Path(os.environ["JAVA_HOME"]) / "bin") + os.pathsep + os.environ["PATH"]
        )
    spark = (
        SparkSession.builder.master("local[4]")
        .appName("Borg endsem")
        .config("spark.driver.memory", "6g")
        .config("spark.sql.shuffle.partitions", "16")
        .config("spark.sql.adaptive.enabled", "true")
        .config("spark.ui.enabled", "false")
        .config("spark.ui.showConsoleProgress", "false")
        .config("spark.sql.session.timeZone", "UTC")
        .getOrCreate()
    )
    spark.sparkContext.setLogLevel("ERROR")
    return spark


def read(spark, path):
    return spark.read.parquet(Path(path).resolve().as_posix())


def save(frame, path):
    # Four bounded, laptop-sized shared products. Arrow avoids Hadoop's Windows chmod dependency.
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + "." + uuid.uuid4().hex + ".tmp")
    pq.write_table(frame.toArrow(), tmp, compression="snappy")
    tmp.replace(path)

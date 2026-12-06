"""Run from the project root: python -m endsem.run full (or fixture)."""

import argparse
import hashlib
import importlib
import json
import platform
import subprocess
import sys
import time
from .contracts import ROOT, RESULTS, SCHEMAS, fixture_rows
from .runtime import session, save

STAGES = ("prepare", "association", "classification", "clustering", "optimization")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["full", "fixture"])
    parser.add_argument(
        "stage", nargs="?", choices=STAGES + ("report", "all"), default="all"
    )
    args = parser.parse_args()
    base = RESULTS if args.mode == "full" else RESULTS / "fixture"
    base.mkdir(parents=True, exist_ok=True)
    data = base / "data"
    if args.stage == "all":
        for stage in STAGES + (("report",) if args.mode == "full" else ()):
            subprocess.run(
                [sys.executable, "-m", "endsem.run", args.mode, stage],
                check=True,
                cwd=ROOT,
            )
        return
    if args.stage == "report":
        from .report import build

        build(base)
        return
    started = time.monotonic()
    spark = session()
    try:
        if args.stage == "prepare":
            data.mkdir(exist_ok=True)
            if args.mode == "fixture":
                for name, rows in fixture_rows().items():
                    save(spark.createDataFrame(rows, SCHEMAS[name]), data / name)
            else:
                from .prepare import prepare

                prepare(spark, data)
                from .verify import verify

                (base / "contract_verification.json").write_text(
                    json.dumps(verify(data), indent=2)
                )
        else:
            out = base / args.stage
            out.mkdir(exist_ok=True)
            importlib.import_module("endsem." + args.stage).run(spark, data, out)
        manifest = {
            "stage": args.stage,
            "elapsed_s": round(time.monotonic() - started, 2),
            "python": platform.python_version(),
            "spark": spark.version,
            "master": spark.sparkContext.master,
            "seed": 42,
            "java": spark.sparkContext._jvm.java.lang.System.getProperty(
                "java.version"
            ),
        }
        if args.stage == "prepare":
            files = (
                list((ROOT / "BigQueryExports").glob("*.csv"))
                + [
                    ROOT / "outputs/tables/02_job_level_features.csv",
                    ROOT / "outputs/tables/02_task_level_features.csv",
                ]
                if args.mode == "full"
                else []
            )
            manifest["inputs"] = {}
            for path in files:
                with path.open("rb") as f:
                    manifest["inputs"][str(path.relative_to(ROOT))] = (
                        hashlib.file_digest(f, "sha256").hexdigest()
                    )
        (base / (args.stage + "_manifest.json")).write_text(
            json.dumps(manifest, indent=2)
        )
    finally:
        spark.stop()


if __name__ == "__main__":
    main()

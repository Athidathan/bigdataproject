"""
Master End-to-End Pipeline Runner for Google Borg Trace Analytics
Course: Analytics and Systems of Big Data (CS5002 / CS5004)
Instructor: Dr. B. Sivaselvan
"""
import sys
import os
import time
import subprocess
from pathlib import Path

# Ensure UTF-8 output
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

from config import ROOT_DIR, TABLES_DIR, FIGURES_DIR

STAGES = [
    ("Phase 1 & 2: Systems, Sampling Audit & Data Cleaning", "src/01_data_audit_cleaning.py"),
    ("Phase 3: Data Integration & Selection (Grain Design)", "src/02_data_integration.py"),
    ("Phase 4: Descriptive Analytics, Outliers & OLAP", "src/03_descriptive_olap.py"),
    ("Phase 5: Data Transformation (Discretization & Normalization)", "src/04_transformation.py"),
    ("Phase 6: Diagnostic Pattern Mining (Apriori & FP-Growth)", "src/05_association_mining.py"),
    ("Phase 7: Predictive Analytics (Supervised Classification)", "src/06_predictive_modeling.py"),
    ("Phase 8: Prescriptive Analytics (SHAP & Policy Simulation)", "src/07_prescriptive_shap.py"),
]

def run_master_pipeline():
    total_start = time.time()
    print("=" * 80)
    print("GOOGLE BORG CLUSTER TRACE ANALYTICS — END-TO-END KDD CODE PIPELINE")
    print("Course: CS5002 Theory & CS5004 Lab Practice | Instructor: Dr. B. Sivaselvan")
    print(f"Working Directory: {ROOT_DIR}")
    print("=" * 80)

    stage_timings = []

    for name, script_rel in STAGES:
        script_path = ROOT_DIR / script_rel
        print(f"\n>>> Executing {name}...")
        print(f"    Script: {script_path}")
        t0 = time.time()
        
        result = subprocess.run(
            [sys.executable, str(script_path)],
            cwd=str(ROOT_DIR),
            capture_output=False
        )

        elapsed = time.time() - t0
        status = "SUCCESS" if result.returncode == 0 else f"FAILED (code {result.returncode})"
        stage_timings.append((name, elapsed, status))
        print(f">>> Finished {name} in {elapsed:.2f}s [{status}]")

        if result.returncode != 0:
            print(f"\n[X] Pipeline halted due to error in {name}!")
            sys.exit(result.returncode)

    total_elapsed = time.time() - total_start
    print("\n" + "=" * 80)
    print(f"PIPELINE EXECUTION COMPLETE — Total Runtime: {total_elapsed:.2f}s ({total_elapsed/60:.2f} minutes)")
    print("=" * 80)

    # Print Summary Table
    print("\nStage Timings Scorecard:")
    for name, elap, stat in stage_timings:
        print(f"  * {name:<62}: {elap:>6.2f}s  [{stat}]")

    # Inventory Generated Artifacts
    tables = list(TABLES_DIR.glob("*.csv"))
    figures = list(FIGURES_DIR.glob("*.png"))

    print(f"\n[✓] Generated {len(tables)} Analytical Tables in outputs/tables/:")
    for t in sorted(tables):
        print(f"    - {t.name} ({t.stat().st_size / 1024:.1f} KB)")

    print(f"\n[✓] Generated {len(figures)} Publication Figures (300 DPI) in outputs/figures/:")
    for f in sorted(figures):
        print(f"    - {f.name} ({f.stat().st_size / 1024:.1f} KB)")

    print("\n" + "=" * 80)

if __name__ == "__main__":
    run_master_pipeline()

"""
Configuration and constants for Google Borg Cluster Workload Analytics.
Course: Analytics and Systems of Big Data (CS5002 / CS5004)
Instructor: Dr. B. Sivaselvan
"""
import os
from pathlib import Path

# Paths
ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "BigQueryExports"
OUTPUTS_DIR = ROOT_DIR / "outputs"
TABLES_DIR = OUTPUTS_DIR / "tables"
FIGURES_DIR = OUTPUTS_DIR / "figures"

TABLES_DIR.mkdir(parents=True, exist_ok=True)
FIGURES_DIR.mkdir(parents=True, exist_ok=True)

# Random Seed for complete reproducibility
RANDOM_SEED = 42

# Borg System Sentinels & Constants
WINDOW_START_US = 600 * 1_000_000  # 600 seconds in microseconds
INF_TIME = 2**63 - 1               # Post-trace / lost sentinel
DEDICATED_MACHINE_ID = -1           # Dedicated unlogged machine sentinel

# Event Type Mapping
TYPE_MAP = {
    0: "SUBMIT",
    1: "QUEUE",
    2: "ENABLE",
    3: "SCHEDULE",
    4: "EVICT",
    5: "FAIL",
    6: "FINISH",
    7: "KILL",
    8: "LOST",
    9: "UPDATE_PENDING",
    10: "UPDATE_RUNNING",
}

# Machine Event Mapping
MACHINE_EVENT_MAP = {
    1: "ADD",
    2: "REMOVE",
    3: "UPDATE",
}

# Vertical Scaling Mapping
VERTICAL_SCALING_MAP = {
    1: "OFF",
    2: "CONSTRAINED",
    3: "FULLY_AUTOMATED",
}

# Scheduler Mapping
SCHEDULER_MAP = {
    0: "Default",
    1: "Batch",
}

# Priority Tiers (Concept Hierarchy)
def get_priority_tier(p: float) -> str:
    """Map raw priority integer to Borg concept hierarchy tier."""
    if p <= 99:
        return "Free"
    elif p <= 115:
        return "Best_Effort_Batch"
    elif p <= 119:
        return "Mid_Tier"
    elif p <= 359:
        return "Production"
    else:
        return "Monitoring"

PRIORITY_TIERS_ORDER = ["Free", "Best_Effort_Batch", "Mid_Tier", "Production", "Monitoring"]

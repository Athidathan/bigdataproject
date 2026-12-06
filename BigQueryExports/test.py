import os
import glob
import pandas as pd

DATA_DIR = "."  # Change this path if running from outside the CSV folder

csv_files = sorted(glob.glob(os.path.join(DATA_DIR, "*.csv")))
print(f"Found {len(csv_files)} CSV files in '{os.path.abspath(DATA_DIR)}'\n")

def fast_row_count(filepath):
    with open(filepath, "rb") as f:
        return sum(buf.count(b"\n") for buf in iter(lambda: f.read(1024 * 1024), b"")) - 1

id_sets = {"collection_id": {}, "machine_id": {}}

for path in csv_files:
    fname = os.path.basename(path)
    size_mb = os.path.getsize(path) / (1024 * 1024)
    rows = fast_row_count(path)
    sample = pd.read_csv(path, nrows=5000, low_memory=False)

    print("=" * 70)
    print(f"FILE: {fname} | Size: {size_mb:.2f} MB | Total Rows: {rows:,} | Cols: {len(sample.columns)}")
    print("-" * 70)
    for col in sample.columns:
        null_pct = sample[col].isna().mean() * 100
        examples = sample[col].dropna().unique()[:3].tolist()
        print(f"  - {col:<26} | {str(sample[col].dtype):<8} | Null(5k): {null_pct:5.1f}% | Ex: {examples}")

    # Full-file check on event 'type' distribution & ID overlap (memory-safe usecols)
    target_cols = [c for c in ["type", "collection_id", "machine_id"] if c in sample.columns]
    if target_cols:
        sub = pd.read_csv(path, usecols=target_cols, low_memory=False)
        if "type" in sub.columns:
            print(f"\n  [Full 'type' distribution]: {sub['type'].value_counts(dropna=False).to_dict()}")
        for key in ["collection_id", "machine_id"]:
            if key in sub.columns:
                uniq = set(sub[key].dropna().unique())
                id_sets[key][fname] = uniq
                print(f"  [Unique {key}]: {len(uniq):,}")
    print()

print("=" * 70)
print("CROSS-TABLE ID OVERLAP CHECK")
print("=" * 70)
for key, table_dict in id_sets.items():
    names = list(table_dict.keys())
    for i in range(len(names)):
        for j in range(i + 1, len(names)):
            t1, t2 = names[i], names[j]
            inter = len(table_dict[t1] & table_dict[t2])
            print(f"  {key}: {t1} ({len(table_dict[t1]):,}) ∩ {t2} ({len(table_dict[t2]):,}) = {inter:,} shared IDs")
import csv
import os
import sys

# Ensure UTF-8 output support across Windows command prompts
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

def count_csv_data(filepath):
    if not os.path.isfile(filepath):
        print(f"Error: File '{filepath}' does not exist.")
        return

    file_size_bytes = os.path.getsize(filepath)
    file_size_mb = file_size_bytes / (1024 * 1024)

    total_rows = 0
    header = []
    num_cols = 0
    total_data_points = 0
    non_empty_data_points = 0
    empty_data_points = 0

    # Stream file line-by-line using standard csv module (memory-efficient for large files)
    with open(filepath, mode="r", encoding="utf-8", errors="replace") as f:
        reader = csv.reader(f)
        try:
            header = next(reader)
            num_cols = len(header)
        except StopIteration:
            print("The CSV file is completely empty.")
            return

        for row in reader:
            total_rows += 1
            total_data_points += len(row)
            for cell in row:
                if cell.strip() != "":
                    non_empty_data_points += 1
                else:
                    empty_data_points += 1

    print("=" * 60)
    print(" CSV DATASET SUMMARY")
    print("=" * 60)
    print(f"File Name:                  {os.path.basename(filepath)}")
    print(f"File Size:                  {file_size_mb:.2f} MB ({file_size_bytes:,} bytes)")
    print(f"Total Rows (excl. header):  {total_rows:,}")
    print(f"Total Columns:              {num_cols:,}")
    print(f"Total Data Points (Cells):  {total_data_points:,}")
    print(f"  * Non-empty Values:       {non_empty_data_points:,}")
    print(f"  * Empty/Null Values:      {empty_data_points:,}")
    print("-" * 60)
    print(f"Columns ({num_cols}):")
    for i, col in enumerate(header, 1):
        print(f"  {i:>2}. {col}")
    print("=" * 60)

if __name__ == "__main__":
    # Check if a custom file was passed as a command line argument
    if len(sys.argv) > 1:
        target_file = sys.argv[1]
    else:
        # Default to collection_events_s.csv or the first .csv in the current directory
        if os.path.exists("collection_events_s.csv"):
            target_file = "collection_events_s.csv"
        else:
            csv_files = [f for f in os.listdir(".") if f.lower().endswith(".csv")]
            target_file = csv_files[0] if csv_files else None

    if not target_file:
        print("Error: No CSV file specified and none found in the current folder.")
        sys.exit(1)

    count_csv_data(target_file)

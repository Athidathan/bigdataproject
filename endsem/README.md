# Running the Borg end-semester experiments

The integrated submission is [Team32_Project_Report.pdf](../outputs/latex_report/Team32_Project_Report.pdf). Its [LaTeX build instructions](../outputs/latex_report/README.md) cover both semester phases and the final reference appendix. The experiment command below also generates the earlier HTML-derived report for comparison.

The [dashboard](../dashboard/README.md) uses the saved experiment summaries and includes a GitHub Pages workflow.

Run these commands from the project root with the Python environment that has PySpark, PyArrow, NumPy, pandas, scikit-learn, matplotlib, Playwright and pypdf. The tested environment uses Python 3.13 and PySpark 4.3 with a 64-bit JDK 17 selected by JAVA_HOME. The report renderer uses installed Chrome on Windows or Playwright Chromium elsewhere.

```powershell
python -m endsem.run fixture
python -m endsem.run full
python -m endsem.verify
python -m endsem.edge_checks
```

The full command rebuilds data, runs association, classification, clustering and optimization sequentially, and prints Part II to PDF before joining it to the original submitted midsemester PDF. Run an individual stage with e.g. `python -m endsem.run full classification`. Use a separate results tree for fixture runs. The two summary CSVs produced during the midsemester pipeline, the original PDF, and the BigQuery CSV exports must be in their original project locations.

## Inputs and reproducibility

The four shared Parquet files in `endsem_results/data` have the schemas in `endsem/contracts.py`. Their filenames are extensionless. Job IDs and timestamps use 64-bit integers. A split belongs to an experiment; the row counts at a cutoff can differ from 60/20/20 when timestamps coincide or a label arrives too late. The implementation stores the actual cutoffs and retained populations in `data/audit.json`. The Windows adapter materializes bounded final tables with Arrow and writes Parquet atomically; feature preparation and model fitting execute in Spark.

Each experiment directory contains a summary.json plus machine-readable evidence. The per-stage manifests record timings and versions. The preparation manifest fingerprints the input exports and original bin assignments. Eligibility requires a known running state and compatible machine at interval start. Windows with internal state changes are excluded retrospectively. The replay assumes observed usage stays fixed after changing reservations, resets history across split boundaries, and measures normalized request-seconds. Resource percentages in the report use separate CPU and memory denominators.

The GA and exhaustive search use the same 256 validation scores. Their comparison assesses which settings the genetic search discovers and its objective gap; it does not benchmark two separate cluster runtimes. Timings for association mining include implementation and Python/JVM overhead.

## Native agent ownership

The orchestration and allocation record is in `endsem_results/agents.json`. Shared code and the final report belong to the lead. The two implementation agents own mutually exclusive experiment modules, tests, and output folders. The separate reviewer writes only under `endsem_results/review/`.


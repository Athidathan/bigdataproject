# Execution contract v1

The lead owns shared data, bootstrap, run orchestration, fixtures and report. Each module exposes run(spark, data, out), where data and out are pathlib Paths, data contains the four named Parquet inputs and out is exclusive to that module. All outputs for a module go under its out directory. Shared input is immutable. Request interface changes from the lead.

Worker A exclusively owns endsem/association/, endsem/optimization/ and their corresponding endsem_results directories. Worker B exclusively owns endsem/classification/, endsem/clustering/ and their corresponding results. Keep tests inside the owning module. The reviewer only writes endsem_results/review/. No worker edits the report, shared files or a sibling's outputs.

Use train/validation/test splits in the inputs. Tune only on validation. Freeze test decisions. Record exact counts, seeds and timings. The association descriptive population uses the original bins and all jobs. Require integer support parity. Classification primary metric is macro-F1. Clustering uses validation silhouette and seed stability. Policy maximizes mean CPU and RAM duration-weighted savings subject to at most one percentage point excess over baseline exceedance for each resource. Score the same windows for every policy.

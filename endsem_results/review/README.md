# Independent audit of the final full run

All checks passed on the active-placement cohort and the final 33-page combined report. The audit reads the raw exports and saved experiment evidence and runs without Spark.

| Area | Independently reproduced |
| --- | --- |
| Association | All 25,746 baskets from the Midsem feature table. Exact supports for all capped itemsets at 10%, 5%, 2% and 1% and all uncapped itemsets at 10%. The uncapped search yielded 3,113 itemsets, 1,368 closed and 17 maximal. The reported rule's antecedent, consequent and joint counts were 3,998, 19,081 and 3,980. |
| Classification cohort | All 23,394 retained jobs and their submit-time features, terminal labels and split assignments from raw collection events. Of 23,430 eligible jobs, 36 crossed a split boundary before their label became available. Just 14 held-out jobs had unseen users. |
| Classification metrics | All 18,752 held-out prediction records across four reported models matched the held-out job IDs and labels. Confusion, per-class metrics, macro-F1 and ranking metrics matched overall and in both seen-user groups. The chosen MLP had validation macro-F1 0.829245 and held-out macro-F1 0.828985, with confusion rows [241, 99] and [124, 4224]. |
| Request alignment | Reconstructed every retained window for a deterministic sample of 513 tasks, including 128 historical tasks with zero retained windows. All 11,401 retained sampled windows matched. The audit also identified 1,282 otherwise eligible windows after teardown, 66 without an active event and five placement disagreements, all excluded by the revised cohort. Across the complete final window table, interval arithmetic, per-task start uniqueness, resource validity and split boundaries passed. |
| Clustering | All 18,047 first-three-window profiles, training scaler values, nearest-centroid validation and test assignments, silhouettes, test WSSSE and retrospective flag counts. K-means fitted four centers. Three were occupied in test, with counts 3,656, 0, 2,252 and 671. Validation and test silhouettes were 0.822072 and 0.840812. |
| Reservation replay | Every stored metric for 256 validation candidates, three validation baselines and four test policies, plus the selected-policy trace. Independently repeated the three seeded GA paths. Chromosome 101 matched the exhaustive optimum among 127 feasible candidates. On 144,392 test windows it saved 4.7944% CPU and 15.5185% RAM request-seconds while increasing exceedance by 0.2466 and 0.0554 percentage points, within the one-point limit for both resources. |
| Submitted PDF | The combined PDF has 25 original Midsem pages followed by eight Part II pages. All 33 page streams, page sizes and extracted text match their source pages. The Part II text matches the current experiment summaries and all eight appended pages were visually inspected from the combined PDF. |

The chronological clustering validation split contains 918 tasks across four jobs, with 916 tasks from its two largest jobs. All 3,533 profiles at the validation/test cutoff came from one job. That job contributes tasks to both periods, so these are task-level results with substantial within-job dependence. The test silhouette describes its three occupied clusters. The resource estimates describe retrospectively eligible windows with stable event intervals and fixed observed demand. Resource advice used earlier completed windows and the request known at the start.

The audit verifies the stored classification scores and selected clustering assignments against the raw cohorts and independent metric implementations. Spark model fitting remains in the main pipeline. Validation classifier metrics are checked through the exported confusion aggregates.

From the project root, run:

```powershell
python endsem_results/review/audit.py --output endsem_results/review/audit_results.json
```

An individual check can be selected with `association`, `jobs`, `asof`, `classification`, `clustering`, `optimization` or `report`.

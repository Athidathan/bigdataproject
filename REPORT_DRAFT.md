# Failure and Success Analytics on Google Borg Cluster Workloads: A KDD Pipeline over the 2019 Collection-Events Trace

**Course:** Analytics and Systems of Big Data  |  **Dataset:** `collection_events_s.csv` (Google Cluster Workload Traces 2019, Borg CollectionEvents v3, sample)  |  **Code:** `src/` (reproducible, seed 42)

## 1. Title & Executive Abstract

This report applies the full Knowledge Discovery in Databases (KDD) process to a 102,776-row sample of the Google 2019 Borg *CollectionEvents* trace. The sample describes the lifecycle of 25,746 job collections submitted by 368 users over a 31.01-day window. We audit data quality, engineer domain features, characterise the workload with descriptive statistics and OLAP roll-up/drill-down, mine association rules with FP-Growth, and predict whether a terminated collection ended normally (`FINISH`) or abnormally (`KILL`, `FAIL`, `EVICT`).

The key findings are the following. (i) Data quality is high except for two structurally sparse columns: `max_per_machine` is 99.63% null and `parent_collection_id` is 35.05% null; both nulls are semantically meaningful rather than errors. (ii) The workload is dominated by Production-tier, scheduling-class-1 collections, and event volume was about 1.85 times higher from day 20 onward. (iii) Abnormal termination is the majority outcome (75.38% of 25,679 terminated collections), and it is overwhelmingly associated with *child* jobs: `is_child_job` has Pearson r = 0.685 with the abnormal label. (iv) FP-Growth recovers the rule `Hierarchy=Child & SchedClass=1 -> Outcome=KILL` with confidence 0.992 and lift 1.335, and a broad success pattern, fully automated vertical scaling with root, class-0 jobs, reaches lift 3.50. (v) Under the specified random stratified split, the tree-based models reach about 0.9764 accuracy and ROC-AUC up to 0.9965. However, one user alone accounts for 56.57% of all collections, and when whole users are held out, macro-F1 falls to 0.625–0.664 and ROC-AUC to 0.701–0.733 (configuration only, mean of five user splits). The headline scores should therefore be read as 'same users seen in training' performance, not as deployable accuracy.

## 2. Introduction & Google Borg System Architecture

**Borg** is Google's cluster manager. Users submit *collections* (jobs, or alloc sets that reserve resources) made of many *instances* (tasks). Borg's scheduler places instances on machines inside a *cell*, and the public 2019 trace records a stream of events per collection. The event types observed here are SUBMIT, QUEUE, ENABLE, SCHEDULE, FAIL, FINISH, KILL, LOST and UPDATE_PENDING; EVICT never occurs as a collection-level event in this sample.

Four attributes matter for the analysis. *Priority* (0–450) determines preemption order and is grouped here into the five official tiers (Free, Best-Effort Batch, Mid-Tier, Production, Monitoring). *Scheduling class* (0–3) expresses latency sensitivity. *Vertical scaling* describes whether the autoscaler is OFF (1), CONSTRAINED (2) or FULLY_AUTOMATED (3). *Scheduler* distinguishes the default Borg scheduler (0) from the batch scheduler (1). A *parent collection* indicates a dependent (child) job, for example a worker fleet launched by a master. When a parent finishes or is killed, Borg also kills its children, which is relevant to Section 5.

The work follows the KDD pipeline (selection, preprocessing, transformation, mining, interpretation), implemented as six scripts in `src/`.

## 3. Data Quality Audit & KDD Preprocessing

### 3.1 Data quality dimensions

*Completeness.* 138,417 of the sample's cells are missing (11.22%), and **all** of them are in two columns. `max_per_machine` is null in 102,392 rows (99.63%): a null means "no per-machine limit", so we impute 0 and add the flag `has_machine_limit` (only 384 rows have a limit). `parent_collection_id` is null in 36,025 rows (35.05%): a null identifies a root job, so we keep the null and derive the binary flag `is_child_job`, which is 1 for 66,751 events (64.9%). No other column has nulls, so the planned mode/median imputers for `vertical_scaling`, `scheduler`, `weight_job` and `is_core` imputed 0 values (`01_imputation_log.csv`).

*Uniqueness.* There are no duplicate rows. The 102,776 events belong to 25,746 distinct collections (about 4.0 events each). There are 25,688 terminal-event rows but only 25,679 unique terminated collections: 9 collections have a repeated terminal row of the same type. We keep the latest terminal event per collection, so a collection can never appear in both train and test sets.

*Validity.* Borg uses special timestamps. 223 events have `time = 0` (pre-trace submissions) and none carry the post-trace sentinel 2^63−1. All other events are in-window (≥ 600 s), spanning 31.01 days. `scheduling_class` stays in 0–3 and `priority` in 0–450. Three collections change priority during their life, so configuration is read from the terminal event. `weight_job` takes a single value (200) throughout, so it is uninformative.

**Table 1 – Attribute taxonomy and missingness**

| attribute | type | nulls | null % | treatment |
|---|---|---|---|---|
| time | Continuous (ratio, microseconds) | 0 | 0.000 | none missing; special values kept as-is, in-window rows used for time analytics |
| type | Nominal | 0 | 0.000 | none missing; mapped to names |
| collection_id | Nominal (identifier) | 0 | 0.000 | none missing; used as grouping key only (never a feature) |
| scheduling_class | Ordinal | 0 | 0.000 | none missing |
| priority | Ordinal (discrete, 0-450) | 0 | 0.000 | none missing; discretised into priority_tier |
| user | Nominal (hashed) | 0 | 0.000 | none missing; train-only top-N frequency encoding |
| max_per_machine | Discrete (count) | 102,392 | 99.630 | 102392 null -> 0 + has_machine_limit flag |
| vertical_scaling | Ordinal | 0 | 0.000 | none missing; mode fallback |
| scheduler | Binary | 0 | 0.000 | none missing |
| parent_collection_id | Nominal (identifier, nullable) | 36,025 | 35.050 | 36025 null = root job -> is_child_job flag |
| weight_job | Continuous | 0 | 0.000 | none missing; zero variance -> excluded from scaling maths |
| is_core | Binary | 0 | 0.000 | none missing; cast to 0/1 |

### 3.2 Domain-driven feature engineering

Collections are bucketed into Borg's priority tiers (concept hierarchy). At collection level the sample contains 420 Free, 2,343 Best-Effort-Batch, 918 Mid-Tier, 21,948 Production (85.5%) and 50 Monitoring collections. We also derive pre-termination lifecycle features by looking only at events strictly earlier than the terminal event: number of prior events, number of updates, `was_queued`, `was_scheduled` and the scheduling delay (first SCHEDULE minus first SUBMIT/QUEUE/ENABLE, in seconds). Terminal duration is deliberately excluded because it would leak the outcome.

### 3.3 Equal-frequency binning and smoothing

`priority` is a poor candidate for equal-frequency binning: 85.5% of events have priority 200, so the quartile edges collapse to just three distinct values and fewer than four bins can be formed. We bin the in-window event time (in hours since the window start) into k = 4 equal-frequency bins. Each bin holds about 25,639 events but has a different width.

**Table 2 – Equal-frequency bins of event time (hours)**

| bin | n | min | max | mean | width (h) |
|---|---|---|---|---|---|
| 0.00 | 25639.00 | 0.01 | 245.76 | 126.72 | 245.75 |
| 1.00 | 25638.00 | 245.79 | 482.60 | 356.71 | 236.81 |
| 2.00 | 25638.00 | 482.61 | 611.69 | 549.03 | 129.08 |
| 3.00 | 25638.00 | 611.69 | 744.00 | 683.62 | 132.31 |

Bin 0 is 246 h wide while bin 2 is only 129 h wide, which reflects the busier second half of the month. *Smoothing by bin means* replaces each value by the bin average and gives an RMSE of 58.37 h against the original values. *Smoothing by bin boundaries* snaps each value to the nearer bin edge and gives 53.53 h. Both smoothers discard a lot of resolution because the bins are wide. Boundary smoothing has the lower error here because it keeps two representative values per bin (the minimum and maximum) while the mean keeps one; the mean is the best *single* value per bin and preserves the bin average, whereas boundaries preserve the extremes.

![Binning and smoothing](01_binning_smoothing.png)

### 3.4 Min-Max versus Z-score

Min-Max maps x to (x − min)/(max − min) and always lies in [0, 1]. Z-score maps x to (x − μ)/σ, giving mean 0 and standard deviation 1 but no bounds.

**Table 3 – Normalisation comparison (population σ)**

| feature | raw_min | raw_max | minmax_min | minmax_max | z_mean | z_std | z_min | z_max |
|---|---|---|---|---|---|---|---|---|
| priority | 0.000 | 450.000 | 0.000 | 1.000 | 0.000 | 1.000 | -4.895 | 6.942 |
| scheduling_class | 0.000 | 3.000 | 0.000 | 1.000 | 0.000 | 1.000 | -1.351 | 2.628 |
| max_per_machine | 0.000 | 1.000 | 0.000 | 1.000 | 0.000 | 1.000 | -0.061 | 16.329 |
| weight_job | 200.000 | 200.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 |

The table confirms both properties. Min-Max has minimum 0 and maximum 1 for every non-constant feature, while Z-score has mean 0 and standard deviation 1. Z-score is unbounded: the rare `max_per_machine = 1` rows reach z = 16.33, `priority` 6.94 and `scheduling_class` 2.63, whereas Min-Max confines everything to [0, 1] but lets a single extreme value define the scale. `weight_job` is constant, so both transforms are undefined (we set it to 0).

## 4. Descriptive, Outlier & OLAP Analytics

### 4.1 Five-number summary, skewness and 1.5×IQR outliers

**Table 4 – Summary statistics and Tukey-fence outliers**

| attribute | min | Q1 | median | mean | Q3 | max | IQR | skewness | outliers % |
|---|---|---|---|---|---|---|---|---|---|
| time_hours (event) | 0.0083 | 246 | 483 | 429 | 612 | 744 | 366 | -0.338 | 0 |
| priority (event) | 0 | 200 | 200 | 186 | 200 | 450 | 0 | -2.34 | 14.5 |
| scheduling_class (event) | 0 | 1 | 1 | 1.02 | 1 | 3 | 0 | 0.937 | 36.1 |
| vertical_scaling (event) | 1 | 2 | 2 | 2.2 | 3 | 3 | 1 | 0.136 | 0 |
| max_per_machine (event) | 0 | 0 | 0 | 0.0037 | 0 | 1 | 0 | 16.3 | 0.374 |
| weight_job (event) | 200 | 200 | 200 | 200 | 200 | 200 | 0 | 0 | 0 |
| events_per_collection | 1 | 4 | 4 | 3.99 | 4 | 5 | 0 | -10.9 | 0.862 |
| sched_delay_s (scheduled collections) | 0 | 0.182 | 0.414 | 278 | 4.31 | 8.2e+04 | 4.12 | 16 | 17.5 |

Mean-versus-median comparison gives the skew direction. Event time is mildly left-skewed (mean 429.0 h < median 482.6 h, skewness -0.34) because activity rises towards the end of the window. `priority` is left-skewed (skewness -2.34): the median and both quartiles are all 200, so the IQR is 0, the Tukey fences collapse onto 200 and every other value counts as an outlier (14.5%, 14,932 events). The same degenerate-IQR artefact gives 36.1% "outliers" for `scheduling_class`. These are real minority populations (Free, batch and Monitoring priorities; scheduling classes 0, 2 and 3) rather than errors, so we keep them; the example shows that IQR fences must be read together with the shape of the data. The scheduling delay is the clearest heavy-tailed variable: median 0.414 s but mean 277.8 s, maximum 82,011 s, skewness 16.0, and 17.5% of values above the upper fence of 10.49 s.

![Box plots with IQR fences](02_boxplots_iqr_outliers.png)

![Lifecycle event distribution](03_lifecycle_event_distribution.png)

### 4.2 OLAP roll-up

Rolling in-window events up from individual timestamps to hourly buckets gives a mean of 137.8 events/hour (median 121, minimum 25), with a peak of 348 events in hour 712 (day 29). Rolling up once more to days shows the quietest day at 1,740 events (day 1) and the busiest at 6,681 (day 30). The trace has a clear regime change: days 0–19 average 2,540 events/day and days 20–30 average 4,705, a ratio of 1.85. SCHEDULE and termination counts track each other closely hour by hour (a collection is normally scheduled once and terminates once), while the arrival group is about twice as large because it counts several events (SUBMIT, QUEUE, ENABLE) per collection.

![OLAP roll-up](04_olap_rollup_hourly_events.png)

### 4.3 OLAP drill-down

At the coarse level the abnormal-termination rate by priority tier is: Free 54.0%, Best-Effort-Batch 63.6%, Mid-Tier 53.0%, Production 77.9% and Monitoring 100.0% (50 collections, 43 of them FAIL).

**Table 5 – Drill-down level 1 (priority tier)**

| priority_tier | collections | FINISH | KILL | FAIL | abnormal rate |
|---|---|---|---|---|---|
| Free | 420 | 193 | 210 | 17 | 0.540 |
| Best_Effort_Batch | 2,343 | 852 | 1,391 | 100 | 0.636 |
| Mid_Tier | 918 | 431 | 474 | 13 | 0.530 |
| Production | 21,948 | 4,847 | 17,002 | 99 | 0.779 |
| Monitoring | 50 | 0 | 7 | 43 | 1.000 |

Drilling down to tier × scheduling class changes the story. Within Production, class 1 collections (15,249 of them) end abnormally 97.4% of the time, while Production class 0 collections (4,347) do so only 17.2%. Mid-Tier class 3 reaches 96.6% (n = 149). Best-Effort-Batch shows a different gradient: class 0 82.5% versus class 2 46.8%. The tier-level number for Production (77.9%) therefore hides a 17.2% to 97.4% range that is invisible without the drill-down. Cells with fewer than 30 collections are greyed out in the heat map.

![OLAP drill-down heat map](05_olap_drilldown_heatmap.png)

### 4.4 Correlation analysis

The Pearson matrix is computed at collection level over numeric and encoded features. Correlation with the abnormal label is strongest for `is_child_job` (r = 0.685), followed by `vertical_scaling` (-0.460), `scheduling_class` (0.209), `priority` (0.130), `scheduler` (-0.098) and scheduling delay (-0.058). For binary variables Pearson r is the φ coefficient. Because `is_child_job` and `vertical_scaling` are themselves correlated (r = -0.375), they should not be read as independent effects; Section 7 shows how much of the child-job effect comes from a single user.

![Pearson correlation matrix](06_pearson_correlation_matrix.png)

## 5. Association Rule Mining via FP-Growth

Each terminated collection becomes a transaction over 21 items drawn from `Tier`, `SchedClass`, `AutoScale`, `Scheduler`, `Hierarchy`, `Core` and `Outcome`. FP-Growth (`mlxtend`) finds frequent itemsets without candidate generation by compressing transactions into an FP-tree. For a rule X → Y: support = P(X ∪ Y), confidence = P(Y | X), lift = confidence / P(Y).

**Choice of support.** The rare outcome FAIL has a base rate of only 1.06%, so the suggested range of 0.02–0.05 would remove it completely: no frequent itemset contains FAIL at min_support ≥ 0.02 (`04_fpgrowth_support_sensitivity.csv`). We use min_support = 0.005, which yields 1,737 frequent itemsets and 848 rules with an Outcome consequent (confidence ≥ 0.30). Keeping rules with lift > 1.2, that leaves 476 candidates, which are highly redundant (a superset of a rule often has the same confidence). Removing every rule whose simpler sub-rule already achieves the same confidence leaves 69 non-redundant rules.

**Table 6 – Selected non-redundant rules (top 3 FINISH rules by lift, the broad FULLY_AUTO success rule, and top 3 KILL rules by confidence)**

| antecedents | consequents | support | confidence | lift |
|---|---|---|---|---|
| Core=False & Hierarchy=Root & SchedClass=1 & Scheduler=Default & Tier=Mid_Tier | Outcome=FINISH | 0.005 | 0.963 | 3.910 |
| Hierarchy=Root & SchedClass=1 & Scheduler=Default & Tier=Mid_Tier | Outcome=FINISH | 0.006 | 0.952 | 3.868 |
| AutoScale=CONSTRAINED & Hierarchy=Root & SchedClass=2 & Scheduler=Batch | Outcome=FINISH | 0.005 | 0.931 | 3.779 |
| AutoScale=FULLY_AUTO & Hierarchy=Root & SchedClass=0 | Outcome=FINISH | 0.136 | 0.861 | 3.497 |
| Hierarchy=Child & SchedClass=1 | Outcome=KILL | 0.586 | 0.992 | 1.335 |
| Hierarchy=Child & Tier=Production | Outcome=KILL | 0.568 | 0.991 | 1.333 |
| Hierarchy=Child & Scheduler=Default | Outcome=KILL | 0.575 | 0.990 | 1.332 |

*Interpretation.* (1) **Success pattern**: root (non-child), scheduling-class-0 jobs with fully automated vertical scaling finish with confidence 0.861 and lift 3.50 at support 0.136, i.e. about 3.50 times more often than the 24.6% base rate. The highest-lift rules (lift ≈ 3.9) describe small Mid-Tier class-1 root populations at support ≈ 0.5%–0.6%; they are strong but cover few collections. (2) **Abnormal pattern**: child jobs in scheduling class 1 are killed with confidence 0.992 and support 0.586. The lift is capped at 1/74.3% ≈ 1.35 because KILL is already the majority outcome, so confidence is the more informative metric here. (3) **FAIL** is nearly unexplained by these categorical items: the best rule (`Hierarchy=Root` → FAIL) has confidence 1.81% and lift 1.71, meaning FAIL is only mildly enriched and cannot be predicted from configuration. Diagnostically, KILL looks like a *hierarchy/lifecycle* effect (children are terminated with the parent) rather than a resource-failure effect.

![FP-Growth rules](07_fpgrowth_rules_scatter.png)

## 6. Predictive Modeling: Baseline versus Advanced

*Note: the specification text supplied for this project ends in the middle of the heading for this section, so Sections 6–8 follow the remaining task list (baseline classifiers, extensions, explainability) in the same order.*

### 6.1 Task definition and leakage control

The task is binary: class 0 = `FINISH` (6,323 collections, 24.62%), class 1 = abnormal (`KILL`, `FAIL`, 19,356 collections, 75.38%). The positive class is therefore the *majority* class, and the **minority class is FINISH**. We report F1 for both classes, and call the FINISH-class F1 the minority-class F1. Features are the nine configuration attributes (including the engineered flags) plus a top-50 user-frequency encoding fitted on the training split only. The 80/20 stratified split uses seed 42 and has 20,543 training and 5,136 test collections, with abnormal rates of 0.7538 and 0.7537. A majority-class predictor scores accuracy 0.7537, so accuracy alone is weak evidence.

### 6.2 Decision tree, Naïve Bayes, k-NN

*Decision tree.* Depth and leaf size are tuned by 5-fold CV on the training data. The entropy (information gain) tree wins narrowly (CV macro-F1 0.9653 vs 0.9649 for Gini; test accuracy 0.9762 vs 0.9759, test macro-F1 0.9679 vs 0.9674); the difference is within CV noise. The selected tree is fully grown ({'max_depth': None, 'min_samples_leaf': 1}). The first levels of the tree (Figure 8) split on `user_freq`: a branch of 11,657 training collections that is pure ABNORMAL appears at the very first split.

*Naïve Bayes.* Gaussian NB reaches accuracy 0.8217 (macro-F1 0.7972); Categorical NB, which models the discrete configuration attributes appropriately, reaches 0.8620 (0.8312) and is used in the comparison. Both trail the other models because the conditional-independence assumption fails (tier, scheduling class, hierarchy and autoscaling move together).

*k-NN and feature scaling.* We compare k = 15 on raw, Min-Max and Z-score features (scalers fitted on the training split):

**Table 7 – k-NN scaling impact (test set)**

| scaling | k | accuracy | f1_macro | f1_minority_finish | roc_auc |
|---|---|---|---|---|---|
| Unscaled (raw) | 15 | 0.9679 | 0.9574 | 0.9362 | 0.9915 |
| Min-Max [0,1] | 15 | 0.9685 | 0.9577 | 0.9363 | 0.9911 |
| Z-score | 15 | 0.9673 | 0.9567 | 0.9352 | 0.9913 |

**The expected advantage of scaling did not appear in the specified setting.** Raw features have macro-F1 0.9574, Min-Max 0.9577 and Z-score 0.9567, a difference of a few thousandths. Without scaling, `priority` holds 99.90% of the total feature variance and would normally dominate Euclidean distance. The reason it does not matter here is that 99.3% of the test feature vectors occur *exactly* in the training set (the features are discrete and a collection's user and configuration repeat), so the nearest neighbours are at distance 0 irrespective of units. We tested this explanation with a stress test (`05_knn_scaling_stress_test.csv`): multiplying or dividing individual features by 1000 changed raw-k-NN macro-F1 by at most 0.001. In the harder lifecycle setting of Section 7 (scenario S5: unseen users, features including `sched_delay_s` with a range of up to 82,011 s) a small advantage appears: raw k-NN reaches macro-F1 0.607 versus 0.644 (Min-Max) and 0.639 (Z-score). That gap is of the same order as the split-to-split standard deviation (≈ 0.071), so it is suggestive rather than conclusive. The theory is therefore sound, but on this benchmark scaling is not a decisive factor, because exact matches dominate in the random split and user effects dominate in the unseen-user split.

![Decision tree](08_decision_tree_viz.png)

### 6.3 Class imbalance: SMOTE and cost-sensitive learning

SMOTE synthesises new minority points by interpolating, x_new = x_i + λ(x_nn − x_i) with λ ∈ [0, 1], and is applied inside a pipeline so that only the training fold is resampled (never the test data). Here the minority is FINISH (5,058 vs 15,485 training collections).

**Table 8 – Effect of imbalance handling (test set)**

| model | imbalance_strategy | f1_macro | prec. (FINISH) | recall (FINISH) | F1 (FINISH) |
|---|---|---|---|---|---|
| Decision Tree | none | 0.9679 | 0.9561 | 0.9470 | 0.9515 |
| Decision Tree | SMOTE | 0.9657 | 0.9249 | 0.9739 | 0.9488 |
| Decision Tree | SMOTENC (categorical-aware) | 0.9655 | 0.9223 | 0.9763 | 0.9485 |
| Decision Tree | cost-sensitive (class_weight=balanced) | 0.9659 | 0.9193 | 0.9810 | 0.9491 |
| Gaussian NB | none | 0.7972 | 0.5835 | 0.9636 | 0.7269 |
| Gaussian NB | SMOTE | 0.7943 | 0.5789 | 0.9652 | 0.7238 |
| k-NN k=15 [Min-Max [0,1]] | none | 0.9577 | 0.9312 | 0.9415 | 0.9363 |
| k-NN k=15 [Min-Max [0,1]] | SMOTE | 0.9571 | 0.9153 | 0.9573 | 0.9359 |

For the decision tree, SMOTE raises FINISH recall from 0.9470 to 0.9739 but lowers precision from 0.9561 to 0.9249, so macro-F1 slips from 0.9679 to 0.9657. A categorical-aware SMOTENC (recall 0.9763) and class-weighting (recall 0.9810, macro-F1 0.9659) give almost the same trade-off. For Gaussian NB and k-NN the effect is negligible. With a 25%/75% imbalance and a strongly separable signal, resampling merely moves the operating point along the precision-recall curve; it is useful only if missing a successful job costs more than a false alarm.

### 6.4 Ensembles: Random Forest and XGBoost

Both ensembles were tuned by 5-fold stratified CV on the training split (grids in `06b_cv_grid_*.csv`). The Random Forest optimum is `{'class_weight': None, 'max_depth': None, 'min_samples_leaf': 1, 'n_estimators': 300}` (CV macro-F1 0.9650 ± 0.0026, CV AUC 0.9945). XGBoost's optimum is `{'learning_rate': 0.05, 'max_depth': 6, 'n_estimators': 400, 'scale_pos_weight': 1.0}` (CV macro-F1 0.9655 ± 0.0018, CV AUC 0.9962); `scale_pos_weight` = 1.0 won over the neg/pos ratio of 0.327, consistent with the finding that re-weighting does not help. The best ensemble by CV macro-F1 is XGBoost.

**Table 9 – Master benchmark on the held-out test set (positive class = abnormal; "FINISH" columns describe the minority class)**

| model | accuracy | recall (abn.) | f1_macro | prec. (FINISH) | recall (FINISH) | F1 (FINISH) | roc_auc | PR-AUC |
|---|---|---|---|---|---|---|---|---|
| Majority-class baseline | 0.7537 | 1.0000 | 0.4298 | 0.0000 | 0.0000 | 0.0000 | 0.5000 | 0.7537 |
| Decision Tree | 0.9762 | 0.9858 | 0.9679 | 0.9561 | 0.9470 | 0.9515 | 0.9933 | 0.9972 |
| Naive Bayes | 0.8620 | 0.8551 | 0.8312 | 0.6657 | 0.8830 | 0.7591 | 0.9319 | 0.9780 |
| Scaled k-NN | 0.9685 | 0.9773 | 0.9577 | 0.9312 | 0.9415 | 0.9363 | 0.9911 | 0.9956 |
| Random Forest | 0.9764 | 0.9848 | 0.9682 | 0.9532 | 0.9510 | 0.9521 | 0.9961 | 0.9986 |
| XGBoost | 0.9749 | 0.9822 | 0.9663 | 0.9458 | 0.9526 | 0.9492 | 0.9965 | 0.9989 |

The four strongest models are close on threshold-based metrics (accuracy 0.9685–0.9764, macro-F1 0.9577–0.9682). The ensembles' advantage shows up mainly in threshold-free metrics: ROC-AUC 0.9961 (RF) and 0.9965 (XGBoost) versus 0.9933 for the tree and 0.9911 for scaled k-NN, and PR-AUC 0.9986/0.9989 versus 0.9972. Differences of 0.001–0.003 in accuracy are smaller than the CV standard deviations, so we do not claim that one ensemble is better than the tuned single tree on thresholded metrics.

![ROC and PR curves](10_roc_pr_curves_comparison.png)

![Confusion matrices](11_confusion_matrices.png)

## 7. Explainability, Generalisation and Threats to Validity

### 7.1 SHAP

SHAP values on the XGBoost model rank `user_freq` first by a wide margin (mean |SHAP| 4.69 in log-odds), followed by `is_child_job` (1.11), `vertical_scaling` (0.91), `scheduling_class` (0.55) and `priority` (0.51). Permutation importance agrees: shuffling `user_freq` reduces test ROC-AUC by 0.273, whereas the next-largest drop (`scheduling_class`) is 0.018. Child status and low vertical scaling push predictions towards ABNORMAL; `has_machine_limit` and `weight_job` contribute essentially nothing.

![SHAP](09_shap_feature_importance.png)

### 7.2 One user dominates the sample

The user-frequency feature is not target leakage in the strict sense (a collection's user is known before it terminates, and the encoding is fitted on the training split only), but it behaves like a *user identity* feature. The reason is visible in the data: the single largest user submitted 14,527 collections, i.e. 56.57% of all terminated collections (the second-largest has 10.4%). All of that user's collections are Production-tier (100.0%), 99.94% are child jobs, and none FINISHED (14,460 KILL, 67 FAIL). Excluding this user, the remaining 11,152 collections have an abnormal rate of 43.3% instead of 75.38%. Consequently (a) the strong `Child → KILL` rule and the child-job correlation are to a large extent the signature of one user's fleet of dependent jobs, and (b) models can score highly by recognising that user.

### 7.3 Generalisation ablation

To quantify this, `07_generalization_ablation.csv` re-evaluates the models under six settings. In the *unseen-user* scenarios (S2, S3, S5) the dominant user stays in the training data (it has no FINISH outcomes and would otherwise make the test set ~97% abnormal), and 20% of the remaining users are held out with all of their collections. Results are means over five random user splits, with about 1,630 test collections from 70 unseen users per split and an average abnormal rate of 53.9%.

**Table 10 – Generalisation ablation (test macro-F1)**

| scenario (macro-F1) | Decision Tree | Random Forest | XGBoost | k-NN raw | k-NN Min-Max | k-NN Z-score |
|---|---|---|---|---|---|---|
| S0 random split, config + user_freq (spec) | 0.968 | 0.968 | 0.966 | 0.957 | 0.958 | 0.957 |
| S1 random split, config only (no user info) | 0.888 | 0.888 | 0.890 | 0.884 | 0.884 | 0.884 |
| S2 unseen-user split, config + user_freq | 0.701 | 0.714 | 0.743 | 0.679 | 0.698 | 0.688 |
| S3 unseen-user split, config only | 0.625 | 0.635 | 0.631 | 0.634 | 0.651 | 0.664 |
| S4 random split, config + lifecycle (no user) | 0.880 | 0.881 | 0.904 | 0.882 | 0.899 | 0.898 |
| S5 unseen-user split, config + lifecycle (no user) | 0.636 | 0.651 | 0.673 | 0.607 | 0.644 | 0.639 |

Removing all user information on a random split (S1) cuts the macro-F1 of the tree and XGBoost from 0.968 to 0.888 and 0.890 (XGBoost AUC 0.964), but that split still shares users between train and test. With genuinely unseen users the picture is clearly weaker: with configuration only (S3), macro-F1 lies between 0.625 and 0.664 and ROC-AUC between 0.701 and 0.733 across models, and the split-to-split standard deviation is large (XGBoost ±0.112 macro-F1) because only a few dozen users are held out. Keeping the user-frequency feature (S2) does not give a reliable benefit for new users (XGBoost 0.743 ± 0.140, AUC 0.783), as expected for an encoding that is 0 for users never seen in training. The lifecycle features (S4, S5) help on a random split (XGBoost macro-F1 0.904, AUC 0.976) but not for unseen users (XGBoost 0.673, AUC 0.735). In short, configuration carries real but modest cross-user signal (AUC around 0.7), and the ≈ 0.97 headline figures depend largely on seeing the same users, and above all the same dominant user, during training.

### 7.4 Threats to validity

The sample is a subset of one trace, so absolute rates should not be extrapolated to Google's fleet. The label merges KILL (user- or parent-initiated) with FAIL (a genuine error); KILL is 19,084 of the 19,356 abnormal outcomes, so "abnormal" mostly means "killed". `weight_job` has no variance, `max_per_machine` is almost empty and `EVICT` never appears. Test numbers for the random split come from a single split and seed.

## 8. Conclusions & Future Work

Tier and class drill-downs reveal heterogeneity that a single aggregate hides; FP-Growth exposes a clear success pattern (autoscaled, root, class-0 jobs) and a clear killed pattern (child, class-1 jobs), but nothing predictive for FAIL; tree ensembles lead on AUC (0.9965 for XGBoost) while a tuned single tree matches them on accuracy (0.9762); SMOTE does not help; and scaling made no measurable difference to k-NN because exact feature matches dominate. Most importantly, SHAP and the unseen-user ablation show that user identity, and in particular a single dominant user, drives much of the predictive power.

Future work should (1) evaluate with group-aware cross-validation by user from the outset (ideally over a larger, more balanced user sample); (2) add instance-level resource usage tables and task-level events; (3) separate KILL by initiator and model FAIL as its own rare-event problem; (4) test other cells and months of the trace to check that the day-20 regime change and the tier patterns generalise; and (5) scale the same pipeline to the full trace using a distributed engine (Spark / BigQuery), since the full 2019 trace is several orders of magnitude larger than this sample.

## References

1. Verma, A. et al. (2015). *Large-scale cluster management at Google with Borg.* EuroSys.
2. Wilkes, J. (2020). *Google cluster-usage traces v3.* Google technical report.
3. Han, J., Kamber, M., Pei, J. (2012). *Data Mining: Concepts and Techniques*, 3rd ed. Morgan Kaufmann.
4. Han, J., Pei, J., Yin, Y. (2000). Mining frequent patterns without candidate generation. SIGMOD.
5. Chawla, N. et al. (2002). SMOTE: Synthetic Minority Over-sampling Technique. JAIR 16.
6. Breiman, L. (2001). Random Forests. *Machine Learning* 45.
7. Chen, T., Guestrin, C. (2016). XGBoost: A scalable tree boosting system. KDD.
8. Lundberg, S., Lee, S.-I. (2017). A unified approach to interpreting model predictions. NeurIPS.

## Appendix – Reproducibility

Run `src/01_preprocessing.py` through `src/06_generate_deliverables.py` in order from the project root (seed 42). Figures (300 DPI) go to `outputs/`, tables to `outputs/tables/`, and the executed notebook to `notebooks/`.

# Google Cluster Data Analytics: How to scope the project

Given your table structure and the fact that your project must include concepts such as classification, Apriori, and other data-mining algorithms, I would scope this as a cluster workload behavior and resource-efficiency analysis project.

The central idea is to understand how jobs behave, how tasks consume resources, and how scheduling and machine characteristics relate to failures and resource usage.

You do not need to analyze every possible relationship in the database. You need a few well-defined questions, the right tables for each question, and a sampling strategy that preserves the patterns you want to discover.

Let's build that plan from the data upward.

# 1. What patterns can we find in each individual table?

## `collection_events` — Job lifecycle and scheduling behavior

Grain: one row per recorded job state change

This table tells you what happens at the job or collection level.

Imagine each `collection_id` is a job, and the table records changes in that job's state over time.

### Patterns to investigate

- Priority distribution: Are most jobs low priority, or is there a substantial population of high-priority jobs?
- Job lifecycle: How many state changes does each job have? Are some jobs much more event-intensive than others?
- Scheduling-class differences: Do different scheduling classes exhibit different event patterns?
- Parent-child relationships: Do jobs with a parent collection behave differently from standalone jobs?
- Vertical scaling: Are particular vertical-scaling settings associated with different lifecycle patterns?
- User or scheduler differences: Do workloads associated with different anonymized users or scheduler values behave differently?

### Example research question

“Do jobs in different priority tiers exhibit different lifecycle patterns and rates of recorded failure-related events?”

You would first need to define the event types correctly and establish which jobs are eligible for each comparison.

### A useful feature table

For many analyses, you should aggregate these events into one row per job.

For example:

| collection_id | priority tier | event count | distinct event types | failure label |
| ------------- | ------------- | ----------- | -------------------- | ------------- |
| J1            | high          | 8           | 4                    | 0             |
| J2            | low           | 3           | 2                    | 1             |
| J3            | medium        | 6           | 3                    | 0             |

These rows are illustrative. The labels and event counts are examples, not actual measurements.

This conversion is important because a single job may generate many event rows. Treating each event as an independent job would distort your analysis.

## `instance_events` — Task scheduling and lifecycle behavior

Grain: one row per recorded task state change

This table moves from the job level to the individual instance level.

The important distinction is that one job can contain multiple tasks, and one task can generate multiple state-change records.

### Patterns to investigate

- Requested resources: Are some scheduling classes associated with higher CPU or memory requests?
- Task migration or reassignment: Do tasks appear on different machines at different points in their recorded history?
- Lifecycle complexity: Do some tasks have many more state transitions than others?
- Eviction-related patterns: What task characteristics are associated with documented eviction events?
- Resource-request mismatch: Are tasks requesting much more CPU or memory than they subsequently use?
- Machine association: Do task outcomes vary with the machine on which they ran?

Do not assume that every change in `machine_id` is a migration or that a particular `type` value means eviction without checking the dataset's event definitions.

### Example research question

“Can task priority, scheduling class, requested CPU, requested memory, and lifecycle history help predict whether a task will experience a documented eviction?”

This could be a classification problem, provided you define the prediction time and ensure the features are available before the outcome occurs.

### A useful feature table

Create one row per task, identified by the combination of `collection_id` and `instance_index`, with features such as:

- Number of event records.
- Distinct event types.
- Requested CPU and memory.
- Priority and scheduling class.
- Number of recorded machine assignments.
- A documented outcome label.

The last point requires care: a task can have multiple attempts or lifecycle episodes. You should decide whether the prediction target is a task's eventual outcome or an individual execution attempt.

## `instance_usage` — Actual resource consumption

Grain: one row per task per usage window, approximately five minutes according to your schema summary

This is likely to be the most expensive table for your project.

It tells you what the tasks actually consumed, rather than what they requested.

### Patterns to investigate

- CPU underutilization: Do tasks request more CPU than they typically use?
- Memory pressure: Which workloads use a large fraction of their assigned memory?
- Usage variability: Are some tasks stable while others have large peaks and troughs?
- Usage over time: Does CPU consumption increase or decrease during a task's lifetime?
- Hardware-performance indicators: Do cycles per instruction or memory accesses per instruction differ across workloads?
- Resource imbalance: Are there tasks with high memory usage but relatively low CPU usage, or vice versa?

### Example research question

“Can task resource requests and workload characteristics predict actual CPU utilization or high-memory usage?”

This supports regression, classification, clustering, and time-series analysis.

### A useful feature table

You generally should not feed every five-minute row directly into every algorithm.

Instead, aggregate usage windows into task-level features such as:

- Mean CPU usage.
- Mean memory usage.
- Maximum observed CPU usage.
- Maximum observed memory usage.
- CPU variability.
- Memory variability.
- Number of usage windows.

You can preserve the original windows for a separate temporal analysis if needed.

Important: `maximum_usage` means the maximum recorded within the relevant usage record; it is not automatically the maximum over the entire task lifetime. Similarly, verify the units and normalization of the usage fields before interpreting them as utilization percentages.

## `machine_events` — Machine availability and capacity changes

Grain: one row per recorded machine change

This table describes the infrastructure on which tasks run.

### Patterns to investigate

- Capacity changes: How does the recorded available CPU and memory capacity change over time?
- Machine additions and removals: When do machines enter or leave the recorded cluster population, according to the documented event types?
- Capacity heterogeneity: Are there different machine-capacity configurations?
- Temporal changes: Are changes in machine capacity associated with changes in task scheduling or resource usage?
- Capacity and outcomes: Do tasks assigned to particular capacity configurations have different outcomes?

### Example research question

“Are changes in available machine capacity associated with changes in task placement or recorded eviction rates?”

This question requires aligning machine events and task events by time. It is not enough to join every machine event to every task assigned to that machine.

## `machine_attributes` — Machine configuration and properties

Grain: one row per recorded machine attribute

This table provides additional context about machines.

A machine can have multiple attributes, and an attribute can change over time.

### Patterns to investigate

- Hardware or platform heterogeneity: Do different platform identifiers or attribute values correspond to different resource-consumption patterns?
- Configuration groups: Can machines be grouped by similar attribute combinations?
- Configuration and performance: Are some configurations associated with higher CPU efficiency or memory usage?
- Configuration changes: Do attribute updates coincide with changes in task behavior?

A complication is that this is a time-dependent table. A machine can have one attribute value at one time and another value later. You should not simply join all historical attribute records to all task records and treat every match as the current configuration.

For the initial project, I would treat this table as optional enrichment rather than a core dependency.

# 2. What can we discover by joining two tables?

The biggest benefit of this dataset comes from connecting related records. However, joins must respect the meaning and grain of each table.

## Recommended two-table joins

A. `collection_events` + `instance_events`

High priority

Question: How do job-level characteristics relate to task scheduling behavior?

Join using `collection_id`, after selecting or aggregating the job-level information appropriately.

Potential patterns:

- Priority and requested-resource differences.
- Scheduling-class differences.
- Job lifecycle complexity versus task lifecycle complexity.
- Job-level outcome labels versus task characteristics.

Pitfall: A job with 10 collection events and 20 task events can produce 200 rows in a direct join. Aggregate or deduplicate the job-level table first, or the result can multiply counts and distort statistics.

B. `instance_events` + `instance_usage`

High priority

Question: How do requested resources and scheduling history relate to actual consumption?

Join using the task identifiers, and use time-aware matching when the question concerns a particular execution period.

Potential patterns:

- Requested CPU versus average CPU consumption.
- Requested memory versus recorded memory usage.
- Resource usage before and after a particular event.
- Resource variability among tasks with similar requests.

Pitfall: Both tables can contain multiple records per task. A direct join on task identifiers alone can produce a many-to-many explosion. Aggregate each side to the intended grain or match the appropriate time intervals.

C. `instance_events` + `machine_events`

Question: Does machine state or capacity relate to task placement and outcomes?

Join on `machine_id` and align the records by time.

Potential patterns:

- Task assignments around machine availability changes.
- Capacity changes near task evictions.
- Differences in task outcomes across machine configurations.

Pitfall: Joining only on `machine_id` connects a task to every historical event for that machine. Instead, define a time window or reconstruct the machine state at the time of the task event.

D. `machine_events` + `machine_attributes`

Question: How does machine configuration relate to machine capacity and changes over time?

Potential patterns:

- Differences in capacity between configuration groups.
- Attribute changes near machine-state changes.
- Machine-level clusters based on capacity and properties.

Pitfall: Attribute records may be historical or marked deleted. Reconstructing the configuration at a specific time requires temporal logic.

E. `collection_events` + `instance_usage`

Question: How does job priority or job type relate to the resource consumption of its tasks?

This is useful for comparing average CPU and memory usage across job categories.

Pitfall: Aggregate job-level information to one row per job, then aggregate usage to the intended task or job level. Do not repeat every job event for every usage window.

My preference is to prioritize joins A and B. They give you a useful path from job characteristics to task behavior and then to actual resource consumption.

# 3. What can we discover by joining three tables?

Two-table joins help us understand one relationship. Three-table joins let us connect job characteristics, task behavior, resource usage, and machine conditions.

These are the combinations I would consider for your project.

## Join 1 — `collection_events` + `instance_events` + `instance_usage`

Recommended core analysis

Research question: Do job and task characteristics explain resource consumption?

Job characteristics

Priority, scheduling class, lifecycle

Task characteristics

Resource requests, task events, machine assignment

Actual usage

Average and peak CPU/memory, usage variability

You could investigate:

- Whether high-priority tasks consume more CPU than low-priority tasks.
- Whether tasks with similar resource requests have different actual usage.
- Whether particular scheduling classes are associated with more variable resource consumption.
- Whether job lifecycle patterns are associated with resource-intensive tasks.

### How does this support machine learning?

You could train a classifier to predict whether a task will be a high-CPU or high-memory consumer.

For example, define the label using the task's usage in a future interval:

- `1` = high CPU consumer.
- `0` = not a high CPU consumer.

Use job priority, scheduling class, and resource requests as features. Ideally, predict usage in a later interval from information available before that interval.

This makes the prediction meaningful rather than using information that already reveals the answer.

## Join 2 — `instance_events` + `instance_usage` + `machine_events`

Research question: Are task outcomes and resource consumption related to machine capacity or machine-state changes?

You can investigate whether tasks behave differently when they run on machines with different recorded capacities, or whether task events occur near machine availability changes.

This is a stronger systems-oriented question because it connects workload behavior with the infrastructure executing it.

However, it requires temporal alignment. A task must be matched to the relevant machine state at the time of its execution, rather than to every machine event in its history.

I would treat this as an extension, not the first analysis you implement.

## Join 3 — `collection_events` + `instance_events` + `machine_events`

Research question: How do job priorities and task placement relate to changes in machine availability?

Potential analyses include:

- Whether particular job categories are disproportionately assigned to certain machine-capacity groups.
- Whether documented task eviction events are associated with machine-state changes.
- Whether task scheduling patterns change around periods of changing machine capacity.

Be careful with causal claims. An association between a machine event and an eviction does not establish that the machine event caused the eviction.

## Join 4 — `instance_events` + `instance_usage` + `machine_attributes`

Research question: Do machine configurations relate to task resource consumption?

You could group machines by verified attributes and compare task usage across the groups.

This is useful if the attribute values can be interpreted meaningfully. If they are anonymized, unknown, or high-cardinality, the analysis may become more complicated than it is worth for the first version.

### Which joins should you actually implement?

I would not attempt every combination. My suggested priority is:

| Priority | Join                                 | Purpose                                           |
| -------- | ------------------------------------ | ------------------------------------------------- |
| 1        | Jobs + task events                   | Understand workload and scheduling behavior       |
| 2        | Task events + usage                  | Compare requested resources with actual usage     |
| 3        | Jobs + task events + usage           | Build the main feature dataset for classification |
| 4        | Task events + usage + machine events | Add machine-capacity context if time permits      |
| 5        | Machine events + machine attributes  | Optional infrastructure analysis                  |

The first three form a coherent project without requiring you to solve every temporal-join problem in the dataset.

# 4. How should you scope the project?

You need a project that is large enough to demonstrate Big Data Analytics concepts but small enough to complete, validate, and explain.

I would use this project title:

Google Cluster Workload Analytics: Resource Utilization, Scheduling Patterns, and Predictive Analysis

The project should answer three main questions.

Question 1 — Descriptive analytics

How do job priorities, task lifecycles, requested resources, and actual resource usage vary across workload categories?

Methods: aggregation, distributions, correlation, time-based summaries.

Question 2 — Association-rule mining

Which combinations of job and task characteristics occur together, and which combinations are associated with particular outcomes?

Methods: Apriori, support, confidence, lift.

Question 3 — Classification

Can information available before a target event predict a task outcome or future high resource usage?

Methods: decision tree or random forest, baseline comparison, precision, recall, F1-score.

These three questions reinforce one another. Descriptive analytics helps you understand the data; Apriori finds co-occurring patterns; classification evaluates whether selected features can predict an outcome.

## What should be included in the minimum viable project?

### Core scope

- `collection_events` for job characteristics and lifecycle.
- `instance_events` for task lifecycle, scheduling, and resource requests.
- `instance_usage` for actual resource consumption.
- One carefully constructed job-level feature table.
- One task-level feature table with a clearly defined prediction target.
- One Apriori analysis.
- One classification experiment.
- A small number of plots and a discussion of sampling limitations.

### Optional extension

Add `machine_events` to study the relationship between recorded machine-state changes and task outcomes.

### Leave out initially

- Reconstructing every machine's complete historical state.
- Joining every machine attribute to every task.
- Complex deep learning.
- Trying to predict every possible event type.
- Full-dataset Apriori.
- Running all algorithms on raw five-minute usage records.

These additions can consume substantial time without necessarily improving the main research question.

# 5. The most important design decision: how should you sample?

This is where I would spend the most thought before writing the final SQL.

Your dataset is large, and the largest table, `instance_usage`, may contain many rows for each task. Moreover, Apriori can become computationally expensive because the number of candidate item combinations grows rapidly.

You need to control three separate things:

1. How much data BigQuery scans.
2. How many rows you store and process.
3. How many transactions and features your algorithms have to analyze.

These are different constraints. A sample can be small enough for Python but still expensive to extract from BigQuery.

## 5.1 First decide what a sample row represents

You should not use the same sampling unit for every analysis.

| Analysis        | Correct sampling unit                  | Why                                                  |
| --------------- | -------------------------------------- | ---------------------------------------------------- |
| Job lifecycle   | Job (`collection_id`)                  | Each job should contribute one job-level observation |
| Task scheduling | Task or execution attempt              | Task events belong to individual instances           |
| Resource usage  | Task, then usage windows               | Windows from the same task are correlated            |
| Apriori         | Transaction, usually a job             | Apriori finds combinations within transactions       |
| Classification  | Entity being predicted, such as a task | The label must correspond to the prediction target   |

A common mistake would be to randomly select 100,000 rows from `instance_usage` and treat them as 100,000 independent tasks.

Those rows might represent only a few thousand tasks, because a task can appear in many usage windows.

That could lead to misleading training and evaluation results.

## 5.2 Why sampling jobs is a good starting point

Suppose we select 5,000 jobs and then extract their related task events and usage records.

This creates a consistent population across the tables. We can connect the records without independently sampling each table.

However, 5,000 jobs do not guarantee a small output. One job may have 5 task-event rows, while another may have 100,000.

So we need to consider both the number of jobs and the number of records those jobs generate.

## 5.3 A better sampling design for your project

I recommend a two-level strategy.

Full job population

Count jobs, inspect priorities, and estimate task-event sizes

Stratified job sample

Preserve priority and other important categories, recording each selection probability

Job-level analysis

One row per job for descriptive analytics and Apriori

Task-level analysis

Selected tasks and aggregated usage features for classification

The reason for this design is that the job-level analysis and task-level analysis need different representations of the data, even if they originate from the same selected jobs.

### What about extremely large jobs?

Use the `job_sizes` table to identify jobs that contribute unusually many task-event rows.

Do not automatically discard large jobs just because they are expensive. They may represent important workload behavior.

Instead:

- Estimate how many rows the selected jobs would produce.
- Reduce the sample size if the expected output is too large.
- Preserve large jobs when they are important, and record their selection probabilities.
- If you deliberately exclude a category of jobs, document that your analysis no longer represents the entire population.

You can also construct a separate workload-size stratum. But if you do this, the selection probability must reflect the combined sampling rules, and the weights must account for those rules.

## 5.4 Should you stratify on eviction and failure?

This is a subtle but important decision.

For descriptive analysis, stratifying on known outcomes can be useful because it ensures that rare outcomes are represented. You can then use inverse-probability weights to estimate population-level statistics.

For classification, however, there is a risk.

Suppose you want to predict whether a task will fail. If you deliberately select equal numbers of failed and successful jobs, the sample's failure rate will no longer reflect the actual population.

That is not necessarily wrong for training, but you must not evaluate the classifier as though the test set had the real-world class distribution.

I recommend two distinct approaches:

- Descriptive and population analysis: Keep track of all selection probabilities and use appropriate weights.
- Classification: Use a train/test split grouped by the entity being predicted, avoid feature leakage, and evaluate on a test population that reflects the intended deployment distribution. If you oversample the training data, account for that when interpreting predicted probabilities.

For the first version of your project, I would stratify by priority and workload size, then handle rare target classes deliberately in the classification stage. I would add outcome-based stratification only when the analysis requires it and the weighting implications are clear.

# 6. How should you sample for Apriori specifically?

Apriori deserves special attention because it works differently from classification.

Classification predicts a target. Apriori discovers items that frequently occur together.

Imagine each job is a shopping basket.

A supermarket transaction might contain:

`{bread, milk, eggs}`

Your cluster-data transaction might contain:

`{high_priority, high_cpu_request, long_lifecycle, evicted}`

These are illustrative item labels. You would derive them from the actual records.

Apriori looks for frequent combinations such as:

- `{high_cpu_request, high_memory_usage}`
- `{batch_priority, long_lifecycle}`
- `{high_cpu_request, evicted}`

You can then calculate support, confidence, and lift to understand how frequently these combinations occur and whether the association is stronger than expected from their individual frequencies.

## 6.1 Make one transaction per job

For the initial Apriori experiment, I recommend creating a job-level transaction table.

Each row should contain one `collection_id` and a set of discrete items derived from that job's characteristics.

For example:

| Job | Transaction items                                     |
| --- | ----------------------------------------------------- |
| J1  | `high_priority`, `high_cpu_request`, `high_cpu_usage` |
| J2  | `batch_priority`, `low_cpu_request`, `low_cpu_usage`  |
| J3  | `batch_priority`, `high_memory_request`, `evicted`    |

Again, these are illustrative transactions.

To build them, you would:

1. Derive job-level priority and lifecycle features from `collection_events`.
2. Aggregate task requests and outcomes from `instance_events`.
3. Aggregate actual resource usage from `instance_usage`, if needed.
4. Convert numerical values into meaningful categories.
5. Create one transaction per job.

For example, you might define CPU usage categories using thresholds derived from the observed distribution. Avoid choosing arbitrary thresholds without checking the data.

## 6.2 Why not run Apriori on raw event rows?

Because the transaction definition determines the meaning of an association.

If you treat every event row as a transaction, Apriori will find combinations of event-level properties, not combinations of job characteristics.

If you treat every usage window as a transaction, the same task may contribute many nearly identical transactions. Long-running tasks may dominate the discovered patterns.

Neither is automatically wrong, but both answer different questions.

For your initial project, job-level transactions are easier to interpret and avoid giving long-running jobs dozens or hundreds of votes simply because they generated more usage windows.

## 6.3 How large should the Apriori sample be?

There is no universally correct number. The appropriate size depends on the number of transactions, the number of distinct items, and the minimum support threshold.

I would begin with a pilot of approximately 5,000–10,000 job transactions, if the source data and available resources permit it.

Then measure:

- Number of transactions.
- Number of distinct items.
- Runtime.
- Number of frequent itemsets.
- Memory usage.
- Stability of the strongest rules across repeated samples or different sample sizes.

If the pilot is too expensive, start smaller.

Also, use a sufficiently meaningful minimum support threshold. If you lower support too far, the number of frequent itemsets can explode.

### A crucial statistical caveat

Standard Apriori calculates support from the transactions you give it. If your sample oversamples rare priority or outcome groups, its support values may not represent the original population.

For your first experiment, I would either:

- Use a uniform probability sample of jobs for Apriori when estimating overall associations, or
- Use a stratified sample with an explicitly weighted association-mining method if your implementation supports it.

Do not assume that ordinary Apriori automatically corrects for the sampling weights stored in your SQL table.

If you want to investigate rare categories, you can also run separate Apriori analyses within those categories. That answers a different question: which patterns occur within that group, rather than which patterns are most common across the entire cluster.

# 7. How should you sample for classification?

For classification, first decide exactly what you want to predict.

I suggest one of these two targets:

Option A — Predict high resource consumption

Use task characteristics and resource requests to predict whether a task will exhibit high CPU or memory usage in a future usage interval.

This is a good first choice because it connects directly to resource efficiency and does not require you to rely on undocumented failure codes.

Option B — Predict a documented eviction outcome

Use information available before an eviction-related event to predict whether a task will experience that outcome.

This is more closely connected to scheduling reliability, but requires careful event-type verification, temporal feature construction, and handling of rare classes.

For either target:

- Aggregate the source data to the entity you are predicting.
- Split training and testing by `collection_id` or another appropriate group identifier, so related records cannot leak across the split.
- Ensure all features are available before the prediction point.
- Keep a test set that reflects the intended population.
- Report precision, recall, F1-score, and the baseline performance, not just accuracy.

If you predict a task's future resource usage, you should not use usage from the same future interval to construct the features. That would leak the answer into the input.

# 8. A practical implementation plan

Here is the sequence I would follow for your project.

1. Inspect the source schema and event definitions.

   Verify the actual meanings of event types, identifier relationships, usage units, and the availability of each field. Inspect a small number of rows rather than exporting the dataset.
2. Estimate the population and scan costs.

   Determine how many jobs exist and how many task-event rows they generate. Check query estimates before materializing large tables.
3. Build the sampling frame.

   Create job metadata, choose strata, record selection probabilities, and select jobs using a reproducible hash-based rule.
4. Build one job-level analytical table.

   Combine job characteristics and aggregated task information. Use this table for descriptive analytics and job-level Apriori transactions.
5. Build one task-level feature table.

   Aggregate usage windows, connect resource requests, and define the prediction target. Use this table for classification.
6. Run a small algorithmic pilot.

   Test Apriori and classification on a manageable sample. Measure runtime, memory usage, class balance, and the stability of results before increasing the sample size.
7. Add machine-level analysis if time permits.

   Join task records to relevant machine states using time-aware logic. This can provide a useful extension without making machine reconstruction a prerequisite for the entire project.

## One final cost distinction

The fact that the dataset is approximately 2.4 TB does not mean you must download 2.4 TB to your laptop. BigQuery can aggregate and filter data in place, and you can export only the smaller results you need.

However, sampling through a hash filter alone generally does not avoid reading the source rows. A sensible workflow is to estimate query bytes, materialize only the outputs you need, and avoid repeatedly scanning the largest tables during experimentation.

My final recommendation: Make the project about workload characteristics, resource consumption, and predictive analysis. Use stratified sampling for the analyses that need representation across workload categories, create a separate job-level transaction table for Apriori, and create a task-level feature table for classification. Start with small pilots, then increase the sample only when the results and costs justify it.
import { escape, figureCards, gallery, hierarchy, integer, lesson, setupFigureViewer, terms, topics } from "./guide.js";

const main = document.querySelector("main");
const breadcrumb = document.querySelector("#breadcrumb");
const decimal = (value, places = 3) => value == null ? "—" : value.toFixed(places);
const percent = (value, places = 2) => value == null ? "—" : decimal(value * 100, places) + "%";
const points = value => (value > 0 ? "+" : "") + decimal(value * 100) + " pp";

const routes = {
  overview: "Overview",
  methods: "The dataset",
  workload: "Workload & usage",
  association: "Job patterns",
  classification: "Predicting job endings",
  clustering: "Grouping tasks",
  reservations: "Reducing reservations",
  figures: "Figure library",
};
const policyNames = {
  original: "Original requests",
  fixed_75pct: "Keep 75% of request",
  fixed_trailing_p95: "Recent use + 25% buffer",
  ga_selected: "Recent use + 10% buffer",
};
const featureNames = {
  priority: "Priority",
  scheduling_class: "Scheduling class",
  scheduler: "Scheduler code",
  vertical_scaling: "Vertical scaling code",
  is_child_job: "Has parent",
  has_machine_limit: "Has machine limit",
};
const modelNames = {
  Majority: "Most-common ending",
  "Gini tree": "Decision tree",
  "Gaussian NB": "Gaussian naive Bayes",
  "MLP [8]": "Neural network (8 hidden units)",
  "MLP [16]": "Neural network (16 hidden units)",
};
const endingNames = { FINISH: "Finished", NON_FINISH: "Other ending", KILL: "Stopped (KILL)", FAIL: "Failed (FAIL)", LOST: "Lost (LOST)" };
const splitNames = { train: "Training", validation: "Validation", test: "Held-out test" };

function hero(label, title, description) {
  return '<section class="hero"><p class="eyebrow">' + label + "</p><h1>" + title
    + "</h1><p>" + description + "</p></section>";
}

function stat(label, value, description, emphasis = false) {
  return '<div class="stat' + (emphasis ? ' emphasis' : '') + '"><dt>' + label
    + '</dt><dd><strong>' + value + '</strong><small>' + description + '</small></dd></div>';
}

function panelHead(title, detail, controls = "") {
  return '<div class="panel-head"><div><h2>' + title + "</h2>"
    + (detail ? '<p class="note">' + detail + '</p>' : '') + "</div>" + controls + "</div>";
}

function select(id, label, values, selected = values[0][0]) {
  const options = values.map(([value, name]) => '<option value="' + escape(value) + '"'
    + (String(value) === String(selected) ? " selected" : "") + ">" + escape(name) + "</option>");
  return '<div class="control"><label for="' + id + '">' + label + '</label><select id="' + id + '">'
    + options.join("") + "</select></div>";
}

function table(headers, rows, caption = "", highlight = -1) {
  return '<div class="table-wrap" tabindex="0" role="region" aria-label="' + escape(caption || headers[0]) + '">'
    + "<table>" + (caption ? '<caption>' + escape(caption) + '</caption>' : '') + "<thead><tr>"
    + headers.map(head => '<th scope="col">' + escape(head) + "</th>").join("")
    + "</tr></thead><tbody>" + rows.map((row, index) => '<tr' + (index === highlight ? ' class="selected"' : '')
      + '><th scope="row"' + (headers[0] === "Traits" ? ' class="items"' : '') + '>' + escape(row[0]) + "</th>" + row.slice(1).map(value =>
        '<td' + (String(value).length > 30 ? ' class="items"' : '') + '>' + escape(value) + "</td>").join("")
      + "</tr>").join("") + "</tbody></table></div>";
}

function readout(entries) {
  return '<dl class="readout">' + entries.map(([label, value]) => "<div><dt>" + label
    + "</dt><dd>" + value + "</dd></div>").join("") + "</dl>";
}

function bars(rows, series, format, scale) {
  const max = scale || Math.max(1e-9, ...rows.flatMap(row => row.values.map(value => value || 0)));
  const legend = series.length < 2 ? "" : '<div class="legend">' + series.map((name, i) =>
    '<span><i class="swatch' + (i ? ' secondary' : '') + '" aria-hidden="true"></i>' + escape(name) + '</span>').join("") + '</div>';
  return legend + '<div class="bar-chart">' + rows.map(row => '<div class="bar-group'
    + (row.highlight ? ' highlight' : '') + '"><strong>' + escape(row.label) + '</strong><div class="bar-lanes">'
    + row.values.map((value, i) => '<div class="bar-lane" aria-label="' + escape(series[i] + " " + format(value))
      + '"><div class="bar-track" aria-hidden="true"><i class="' + (i ? 'secondary' : '')
      + '" style="--bar:' + (Math.max(0, value || 0) / max * 100) + '%"></i></div><span>' + format(value)
      + '</span></div>').join("") + '</div></div>').join("") + '</div>';
}

function policyChart(target, rows, mode) {
  const excess = mode === "exceedance";
  const label = excess ? "How often did demand exceed the request?" : "How much reservation did each rule save?";
  const controls = '<div class="segments" role="group" aria-label="Chart metric">'
    + [["savings", "Savings"], ["exceedance", "Extra shortfalls"]].map(([value, name]) =>
      '<button type="button" data-chart="' + value + '" aria-pressed="' + (mode === value) + '">' + name + "</button>").join("")
    + '</div>';
  const suffix = excess ? "A shortfall means average use exceeded the request. A rise from 10% to 11% is +1 percentage point (pp)."
    : "Savings are measured against the original requests across the same windows. Longer windows count more.";
  target.innerHTML = panelHead(label, integer(rows[0].windows) + " later task windows replayed", controls)
    + bars(rows.map(row => ({
      label: policyNames[row.name], highlight: row.name === "ga_selected",
      values: excess ? [row.cpu_excess_rate, row.mem_excess_rate] : [row.cpu_savings, row.mem_savings],
    })), ["CPU", "RAM"], excess ? points : percent)
    + '<p class="note chart-foot">' + suffix + "</p>";
  target.querySelectorAll("[data-chart]").forEach(button => button.addEventListener("click", () => {
    policyChart(target, rows, button.dataset.chart);
    target.querySelector('[aria-pressed="true"]').focus();
  }));
}

function overview(data) {
  const best = data.optimization.test.find(row => row.name === "ga_selected");
  const questions = ["workload", "association", "classification", "clustering", "reservations"];
  main.innerHTML = hero("Google Borg · May 2019", "How Google’s computers share work",
    "Borg decides where Google’s computing jobs run. This project follows a sample of its records to see what jobs asked for, what they used, and how those decisions could improve.")
    + '<div class="split intro-split"><section class="panel dataset-card"><h2>What is in this dataset?</h2>'
    + '<p>Google recorded a month of activity across eight pools of machines. Our project uses a sample of that record. We can follow jobs as they arrive, see where their tasks ran, and compare reserved CPU and memory with measured use.</p>'
    + hierarchy() + '<a class="soft-link" href="#methods">Start with the dataset</a></section>'
    + '<section class="panel policy"><h2>Why reservations matter</h2><p>Imagine one task asks for 10 units of CPU but usually uses only 4. Reserving all 10 leaves fewer units available to other work. Reserving just 4 can be too little if demand spikes.</p>'
    + '<div class="example-allocation"><div><span>4 usually used</span><span>6 spare on average</span></div><small>Illustrative example · 10 units requested</small></div>'
    + '<p>We tested a rule that uses the task’s recent history to balance those two risks.</p></section></div>'
    + '<div class="section-head"><h2>Questions we asked</h2></div><div class="experiments">'
    + questions.map(route => '<a class="experiment" href="#' + route + '"><span class="nav-icon '
      + route + '-icon" aria-hidden="true"></span><h3>' + topics[route].title + '</h3><p>' + topics[route].description + '</p></a>').join("")
    + '</div><section class="panel overview-result"><div><h2>What happened when we reserved less?</h2><p>In a replay of '
    + integer(best.windows) + ' later observations, the chosen rule reduced the amount reserved over time. The share of windows where demand was above the request rose by '
    + decimal(best.cpu_excess_rate * 100) + ' percentage points for CPU and '
    + decimal(best.mem_excess_rate * 100) + ' for memory.</p>'
    + '<a class="soft-link" href="#reservations">See the savings and trade-offs</a></div>'
    + '<dl class="stats">' + stat("CPU saved", percent(best.cpu_savings), "Of the original reservation")
    + stat("Memory saved", percent(best.mem_savings), "Of the original reservation", true) + '</dl></section>'
    + '<p class="overview-library"><a href="#figures">Browse all ' + integer(data.figures.length) + ' project figures</a></p>';
}

function workload(data) {
  main.innerHTML = hero("Midsemester · Exploratory analysis", topics.workload.title, topics.workload.description)
    + lesson("workload") + '<section class="panel">'
    + panelHead("Unused share of requested resources", "Average use across the original task history")
    + bars([{label:"CPU",values:[data.midsem[0] / 100]},{label:"Memory",values:[data.midsem[1] / 100]}],
      ["Unused share"], percent, 1)
    + '<p class="note chart-foot">For every 100 units requested in this sample, roughly 59 CPU units and 74 memory units were above average use. This is a pooled summary. Individual tasks vary, and short bursts can be hidden by the average.</p></section>'
    + terms("How to read workload figures", [
      ["CPU and RAM", "CPU measures processing use. RAM is the working memory a task occupies. The trace reports each on a normalized scale."],
      ["Request and use", "The request is the amount a task asks Borg to reserve. Measured use is how much it actually used, averaged over an observation."],
      ["Roll-up and drill-down", "A roll-up adds records into larger buckets, such as hours or days. A drill-down separates a total by settings, such as priority and scheduling class."],
      ["Outlier", "An observation far from most others. A very long waiting time or exceptionally large job can be real. The plots flag cases for inspection."],
    ]) + gallery(data, "workload");
}

function association(data) {
  const { benchmark, itemsets, outcome_rule: rule, uncapped_10pct: uncapped, basket_count: total } = data.association;
  const supportOptions = benchmark.map(row => [Math.round(row.min_support * 100), percent(row.min_support, 0)]);
  const itemLabels = {
    AutoScale: "Automatic sizing", CPUReq: "CPU request", MemReq: "Memory request", Fleet: "Task count",
    Hierarchy: "Job role", Limit: "Machine limit", Outcome: "Ending", SchedClass: "Scheduling class",
    Scheduler: "Scheduler", Symptom: "Task event", Tier: "Priority tier",
  };
  const categoryLabels = {
    HighCPU: "high", LowCPU: "low", MedCPU: "medium", HighMem: "high", LowMem: "low", MedMem: "medium",
    LargeFleet: "many tasks", SingleTask: "one task", SmallFleet: "few tasks", NoLimit: "none recorded",
    KILL: "stopped (KILL)", FINISH: "finished (FINISH)", FAIL: "failed (FAIL)",
    TaskEviction: "task eviction", TaskFailure: "task failure",
  };
  function itemName(item) {
    const [key, value] = item.split("=", 2);
    return key in itemLabels && value ? itemLabels[key] + " – " + (categoryLabels[value] || value.replaceAll("_", " ").toLowerCase()) : item;
  }
  main.innerHTML = hero("Association mining · End semester", topics.association.title, topics.association.description)
    + lesson("association")
    + '<div class="split"><section class="panel" id="association-chart"></section>'
    + '<section class="panel">' + panelHead("A pattern worth investigating", "High CPU request and medium memory request")
    + '<p class="rule">How many matching jobs were recorded as stopped (KILL)?</p>'
    + readout([["Support", percent(rule.support)], ["Confidence", percent(rule.confidence)], ["Lift", decimal(rule.lift, 2) + "×"]])
    + '<p class="note">' + integer(rule.joint_count) + ' of ' + integer(rule.antecedent_count)
    + ' matching jobs were stopped, compared with ' + percent(rule.consequent_prevalence)
    + ' across all ' + integer(total) + ' jobs. Some KILL events are ordinary cancellations. The association alone leaves the cause open.</p></section></div>'
    + terms("What do support, confidence, and lift mean?", [
      ["Support", "The share of all jobs that had both the listed settings and the ending."],
      ["Confidence", "Among jobs with those settings, the share that had that ending."],
      ["Lift", "The confidence divided by the ending’s rate among all jobs. A lift of 1.34× means the ending was 1.34 times as common in this group."],
    ])
    + '<section class="panel">' + panelHead("Explore common combinations", "Each row counts jobs that share all the listed traits. Try searching for CPU or changing the minimum share of jobs.")
    + '<div class="controls">' + select("support", "Minimum share of jobs (support)", supportOptions, 1)
    + select("length", "Number of traits", [["all","Any number"],[1,"One trait"],[2,"Two traits"],[3,"Three traits"]])
    + '<label class="control search" for="pattern-query">Search traits<input type="search" id="pattern-query" placeholder="e.g. CPU request"></label></div>'
    + '<div id="itemset-results"></div><div class="pagination"><small id="itemset-count" role="status"></small>'
    + '<div><button class="button" type="button" id="previous">Previous</button><button class="button" type="button" id="next">Next</button></div></div>'
    + '</section><section class="panel flow-panel">' + panelHead("How fast were the two methods?", "Elapsed seconds on the same sampled jobs")
    + bars(benchmark.map(row => ({ label: percent(row.min_support, 0) + " minimum", values: [row.eclat_seconds, row.fp_growth_seconds] })),
      ["ECLAT", "FP-Growth"], value => decimal(value, 2) + " s")
    + '<p class="note chart-foot">Both found the same combinations and job counts. FP-Growth completed faster in these runs. Timings depend on the implementations and the sample.</p></section>'
    + terms("How can we summarize longer combinations?", [
      ["Closed combinations", "A combination is closed when adding any new trait would reduce its job count."],
      ["Maximal combinations", "A combination is maximal when adding any new trait would make it too rare to meet the minimum share."],
      ["Example at 10%", "With no limit on the number of traits, the algorithms found " + integer(uncapped.itemsets)
        + " frequent combinations, including " + integer(uncapped.closed) + " closed and " + integer(uncapped.maximal) + " maximal combinations."],
    ]) + gallery(data, "association");

  const chart = document.querySelector("#association-chart");
  chart.innerHTML = panelHead("More patterns appear at lower thresholds", "Combinations of one, two, or three job traits")
    + bars(benchmark.map(row => ({ label: percent(row.min_support, 0), values: [row.itemsets] })), ["Itemsets"], integer)
    + '<p class="note chart-foot">At 10%, a combination had to appear in at least ' + integer(benchmark[0].min_support_count)
    + ' jobs to count. Lowering that requirement includes more combinations.</p>';
  const support = document.querySelector("#support");
  const length = document.querySelector("#length");
  const query = document.querySelector("#pattern-query");
  const previous = document.querySelector("#previous");
  const next = document.querySelector("#next");
  const perPage = 12;
  let page = 0;
  function update() {
    const term = query.value.trim().toLowerCase();
    const filtered = itemsets[support.value].filter(([items]) =>
      (length.value === "all" || items.length === Number(length.value))
      && (items.join(" ") + " " + items.map(itemName).join(" ")).toLowerCase().includes(term)).sort((a, b) => b[1] - a[1]);
    const start = page * perPage;
    const rows = filtered.slice(start, start + perPage);
    document.querySelector("#itemset-results").innerHTML = rows.length
      ? table(["Traits", "Matching jobs", "Share of jobs"], rows.map(([items, count]) => [items.map(itemName).join(" · "), integer(count), percent(count / total)]))
      : '<p class="note">No combinations match these filters.</p>';
    document.querySelector("#itemset-count").textContent = rows.length
      ? integer(start + 1) + "–" + integer(start + rows.length) + " of " + integer(filtered.length) + " combinations" : "0 combinations";
    previous.disabled = page === 0;
    next.disabled = start + perPage >= filtered.length;
  }
  for (const control of [support, length, query]) control.addEventListener("input", () => { page = 0; update(); });
  previous.addEventListener("click", () => { page -= 1; update(); });
  next.addEventListener("click", () => { page += 1; update(); });
  update();
}

function classification(data) {
  const model = data.classification;
  const modelOptions = Object.keys(model.validation).map(name => [name, modelNames[name] || name]);
  const neural = model.test[model.selected].metrics;
  const majority = model.test.Majority.metrics;
  main.innerHTML = hero("Job classification · End semester", topics.classification.title, topics.classification.description)
    + lesson("classification")
    + '<p class="callout result-callout"><strong>What counts as an ending?</strong> We predict “Finished” or “Other ending.” The second group allows KILL, FAIL, and LOST. There were no LOST cases in the evaluated sample. Most “Other” endings were recorded as KILL, which can include a routine cancellation.</p>'
    + '<section class="panel feature-result"><h2>Why accuracy needs context</h2><p>Guessing the most common ending was right '
    + percent(majority.accuracy, 1) + ' of the time on the later test jobs. It caught zero jobs that finished. The chosen neural network correctly recognized '
    + integer(neural.confusion_matrix[0][0]) + ' of ' + integer(neural.per_class.FINISH.support)
    + ' finished jobs and ' + percent(neural.per_class.NON_FINISH.recall, 1) + ' of other endings.</p></section>'
    + terms("How to read the model scores", [
      ["Accuracy", "The share of all jobs the model classified correctly. It can look high when one ending is much more common."],
      ["Precision and recall", "Precision asks how often the model was right when it predicted a class. Recall asks how many jobs of that class it caught."],
      ["Macro-F1", "Compute F1, a balance of precision and recall, separately for each class and average the two. Each type of ending gets equal weight."],
      ["ROC-AUC and average precision", "Both measure how the model ranks jobs as the decision cutoff moves. ROC-AUC compares correct alerts with false alarms. Average precision summarizes the precision–recall trade-off."],
    ])
    + '<div class="split"><section class="panel">'
    + panelHead("Compare predictions on later jobs", "The test set is the final check. The validation set helped choose which model to test.")
    + '<div class="controls">' + select("class-split", "Which jobs?", [["test","Final test"],["validation","Validation"]])
    + select("user-group", "User group", [["all","All jobs"],["seen","Seen in training"],["unseen","Unseen in training"]])
    + '</div><div id="class-comparison"></div></section><section class="panel">'
    + panelHead("Where did the model get it right?", "Rows show what happened. Columns show what the model guessed. Matches along the diagonal are correct.")
    + select("class-model", "Model", modelOptions, model.selected)
    + '<div id="confusion"></div></section></div>'
    + '<section class="panel">' + panelHead("Try two real examples", "Both jobs were stopped. The model guessed one correctly and expected the other to finish.")
    + '<div class="controls">' + select("prediction-case", "Example", [["first_correct_positive","Correctly flagged a stopped job"],["first_misclassified","Mistook a stopped job for a finish"]])
    + select("prediction-sensitivity", "Priority input", [["observed","Use the original priority"],["alternate","Try the alternate priority"]])
    + '</div><div id="prediction-detail"></div>'
    + terms("What do the six input fields mean?", [
      ["Priority and scheduling class", "Settings that describe relative importance and how time-sensitive the work is."],
      ["Scheduler and vertical scaling", "Which scheduling mode handled the job, and how automatic changes to task resource sizes were configured."],
      ["Parent job and machine limit", "Whether the record names a parent job and whether it contains a limit on instances per machine. A value of 1 means the field was present."],
    ]) + '</section>' + gallery(data, "classification");

  const split = document.querySelector("#class-split");
  const group = document.querySelector("#user-group");
  const picker = document.querySelector("#class-model");
  function compare() {
    const isTest = split.value === "test";
    group.disabled = !isTest;
    if (!isTest) group.value = "all";
    const models = isTest ? Object.fromEntries(Object.entries(model.test).map(([name, row]) =>
      [name, group.value === "all" ? row.metrics : row.by_user[group.value]])) : model.validation;
    for (const option of picker.options) {
      option.hidden = !Object.hasOwn(models, option.value);
      option.disabled = option.hidden;
    }
    if (!Object.hasOwn(models, picker.value)) picker.value = model.selected;
    const rows = Object.entries(models);
    const picked = models[picker.value];
    document.querySelector("#class-comparison").innerHTML =
      table(["Model", "Macro-F1", "Accuracy", "ROC-AUC", "Avg. precision"], rows.map(([name, metrics]) => [
        modelNames[name] || name, decimal(metrics.macro_f1), percent(metrics.accuracy), decimal(metrics.roc_auc), decimal(metrics.average_precision),
      ]), integer(picked.rows) + " jobs · " + percent(picked.positive_prevalence, 1) + " had other endings", rows.findIndex(([name]) => name === picker.value))
      + (group.value === "unseen" ? '<p class="note">Only ' + integer(picked.rows) + ' test jobs came from unseen submitters, so the scores for this group can change a lot with one error.</p>' : "");
    document.querySelector("#confusion").innerHTML = table(["Actual", "Guessed finished", "Guessed other"],
      picked.confusion_matrix.map((row, index) => [index ? "Other ending" : "Finished", ...row.map(integer)]))
      + '<p class="note">Finished jobs caught <strong>' + percent(picked.per_class.FINISH.recall)
      + '</strong> · Other endings caught <strong>' + percent(picked.per_class.NON_FINISH.recall) + '</strong></p>';
  }
  for (const control of [split, group, picker]) control.addEventListener("change", compare);
  compare();

  const example = document.querySelector("#prediction-case");
  const sensitivity = document.querySelector("#prediction-sensitivity");
  function showPrediction() {
    const saved = model.examples[example.value];
    const replay = model.sensitivity.find(row => row.case === example.value);
    const alternate = sensitivity.value === "alternate";
    const prediction = alternate ? replay.changed_prediction : saved.prediction;
    const scores = alternate ? replay.changed_scores : saved.scores;
    const inputs = { ...saved.features, priority: alternate ? replay.to_value : replay.from_value };
    document.querySelector("#prediction-detail").innerHTML =
      '<p class="note"><strong>Job ' + escape(saved.collection_id) + '</strong> · Recorded ' + escape(endingNames[saved.observed_outcome])
      + ' · Predicted ' + escape(endingNames[prediction]) + '</p>'
      + readout([["Finished score", percent(scores.FINISH)], ["Other ending score", percent(scores.NON_FINISH)],
        ["Change in other score", alternate ? points(replay.change_in_non_finish_score) : "—"]])
      + table(["Submission input", "Value"], Object.entries(inputs).map(([key,value]) => [featureNames[key], value]))
      + '<p class="note">The larger score wins. Changing priority here changes one input to the saved model. The recorded job ending stays the same.</p>';
  }
  example.addEventListener("change", showPrediction);
  sensitivity.addEventListener("change", showPrediction);
  showPrediction();
}

function clustering(data) {
  const { profiles, test, selected, validation, splits } = data.clustering;
  const largest = profiles.reduce((a, b) => b.test_rows > a.test_rows ? b : a);
  main.innerHTML = hero("Task clustering · End semester", topics.clustering.title, topics.clustering.description)
    + lesson("clustering")
    + '<section class="panel feature-result"><h2>What did the groups show?</h2><p>We fitted ' + selected.k + ' groups. Later tasks fell into '
    + test.assigned_clusters + ' of them. The largest group contained ' + percent(largest.test_fraction, 1)
    + ' of test tasks. Its typical task used about ' + percent(largest.test_median_cpu_ratio_mean, 0)
    + ' of its CPU request across its first three windows, so early average CPU use could be above the request.</p></section>'
    + '<dl class="stats">' + stat("Tasks used to find groups", integer(splits.train.rows), "Training period")
    + stat("Tasks used to choose the fit", integer(splits.validation.rows), "Validation period")
    + stat("Later tasks checked", integer(test.rows), test.assigned_clusters + " groups had tasks")
    + stat("Group separation", decimal(test.silhouette), "Test silhouette · higher is clearer", true)
    + '</dl><div class="split even"><section class="panel">'
    + panelHead("Explore the groups on later tasks", "Switch from task counts to the typical share of each requested resource used.")
    + select("profile-view", "Compare by", [["test_rows","Number of tasks"],["test_median_cpu_ratio_mean","Typical CPU used / requested"],["test_median_mem_ratio_mean","Typical memory used / requested"]])
    + '<div id="profile-chart"></div></section><section class="panel">'
    + panelHead("The profiles that define each group", "These centers come from training. A value of 1.00 means use matched the request.")
    + table(["Group", "Later tasks", "CPU center", "RAM center"], profiles.map(row => [
      row.cluster, integer(row.test_rows), decimal(row.training_center_cpu_ratio_mean, 2), decimal(row.training_center_mem_ratio_mean, 2),
    ])) + '<p class="note">One center describes an extreme training example. Group 1 had no later tasks, so there is no typical use to display for it.</p></section></div>'
    + terms("How did we pick the number of groups?", [
      ["Silhouette", "A score from −1 to 1. A higher value means tasks tend to be closer to their own group than to nearby groups."],
      ["k and seed", "k is the requested number of groups. A seed controls where an algorithm starts. We compared several starts to see how much the answer changed."],
      ["Seed SD and pairwise ARI", "Seed SD shows how much silhouette varied across starts. Adjusted Rand Index (ARI) measures whether different starts put the same tasks together. A value of 1 means exact agreement."],
    ])
    + '<section class="panel">' + panelHead("Comparing ways to group tasks", "We used the average validation silhouette to choose a method and the number of groups.")
    + table(["Algorithm", "k", "Mean silhouette", "Seed SD", "Pairwise ARI"], validation.map(row => [
      row.algorithm, row.k, decimal(row.mean_validation_silhouette), decimal(row.sd_validation_silhouette), decimal(row.mean_validation_pairwise_ari),
    ]), "", validation.findIndex(row => row.algorithm === selected.algorithm && row.k === selected.k))
    + '<p class="note">Two jobs supplied 916 of the 918 validation tasks. Those tasks can resemble one another because they belong to the same job, so the scores give limited evidence about brand-new workloads.</p></section>'
    + gallery(data, "clustering");
  const metric = document.querySelector("#profile-view");
  function update() {
    const isCount = metric.value === "test_rows";
    document.querySelector("#profile-chart").innerHTML = bars(profiles.map(row => ({ label: "Group " + row.cluster, values: [row[metric.value]] })),
      [metric.selectedOptions[0].text], isCount ? integer : value => percent(value, 1));
  }
  metric.addEventListener("change", update);
  update();
}

function reservations(data) {
  const optimization = data.optimization;
  const candidates = optimization.validation.filter(row => row.name.startsWith("candidate_"));
  const { lookbacks, percentiles } = optimization.policy_grid;
  const selected = optimization.test.find(row => row.name === "ga_selected");
  const original = optimization.test.find(row => row.name === "original");
  main.innerHTML = hero("Reservation replay · End semester", topics.reservations.title, topics.reservations.description)
    + lesson("reservations")
    + '<section class="panel feature-result"><h2>The chosen rule uses recent demand</h2><p>Use the past ' + selected.lookback
    + ' complete windows. Estimate near-high use with the ' + selected.percentile
    + 'th percentile, add a ' + selected.cpu_headroom_pct + '% CPU buffer and a ' + selected.mem_headroom_pct
    + '% memory buffer, and cap both at the original request. Until enough history has arrived, keep the original amount.</p></section>'
    + '<div class="split"><section class="panel" id="policy-chart"></section><section class="panel">'
    + panelHead("The cost of saving reservation", "How much more often did average use go above the request?")
    + readout([["CPU shortfalls", points(selected.cpu_excess_rate)], ["RAM shortfalls", points(selected.mem_excess_rate)], ["Still gathering history", percent(selected.warmup_rate, 1)]])
    + '<p class="note">With the original requests, demand already exceeded the reserved CPU in ' + percent(original.cpu_exceedance_rate)
    + ' of windows and the reserved RAM in ' + percent(original.mem_exceedance_rate)
    + '. We allowed each rate to rise by at most 1 percentage point. The chosen rule stayed within that limit on the later windows.</p></section></div>'
    + terms("What do the replay settings mean?", [
      ["Window and lookback", "One window is one recorded interval of task use, often five minutes. The lookback is how many complete windows the rule remembers."],
      ["95th percentile and buffer", "The 95th percentile estimates a value near the high end of recent use. The buffer adds a percentage of that estimate as breathing room."],
      ["Request-seconds", "The size of a request multiplied by how long it applies. A reduction for a long interval counts more than the same reduction for a short interval."],
      ["Search and validation", "We searched for settings on the validation period. The genetic search keeps promising combinations and varies their settings. We checked its choice against every setting in the grid before testing on later data."],
    ])
    + '<section class="panel">' + panelHead("Try the settings we compared", integer(optimization.feasible_candidates) + " of "
      + integer(optimization.candidate_count) + " settings stayed within the shortfall limit on validation.")
    + '<div class="controls">' + select("lookback", "How many past windows?", lookbacks.map(value => [value, value]), selected.lookback)
    + select("percentile", "Which usage percentile?", percentiles.map(value => [value, value + "th"]), selected.percentile)
    + select("feasible", "Limit on extra shortfalls", [["all","All settings"],["yes","Within limit"],["no","Above limit"]])
    + '</div><div id="policy-grid"></div><p class="note">These rows use the earlier validation period. The main chart shows what happened on the later test period.</p></section>'
    + gallery(data, "reservations");
  policyChart(document.querySelector("#policy-chart"), optimization.test, "savings");
  const lookback = document.querySelector("#lookback");
  const percentile = document.querySelector("#percentile");
  const feasible = document.querySelector("#feasible");
  function update() {
    const rows = candidates.filter(row => row.lookback === Number(lookback.value)
      && row.percentile === Number(percentile.value)
      && (feasible.value === "all" || row.feasible === (feasible.value === "yes")))
      .sort((a,b) => b.objective - a.objective);
    const highlight = rows.findIndex(row => row.lookback === selected.lookback && row.percentile === selected.percentile
      && row.cpu_headroom_pct === selected.cpu_headroom_pct && row.mem_headroom_pct === selected.mem_headroom_pct);
    document.querySelector("#policy-grid").innerHTML = rows.length
      ? table(["CPU / RAM buffer", "CPU saved", "RAM saved", "Extra CPU shortfalls", "Extra RAM shortfalls", "Limit"], rows.map(row => [
        row.cpu_headroom_pct + "% / " + row.mem_headroom_pct + "%", percent(row.cpu_savings),
        percent(row.mem_savings), points(row.cpu_excess_rate), points(row.mem_excess_rate), row.feasible ? "Within" : "Over",
      ]), integer(rows.length) + " matching settings", highlight)
      : '<p class="note" role="status">No settings match this budget filter.</p>';
  }
  for (const control of [lookback, percentile, feasible]) control.addEventListener("change", update);
  update();
}

function methods(data) {
  const audit = data.audit;
  const cohorts = [
    ["Jobs described by traits", audit.job_baskets], ["Jobs with a known ending", audit.job_examples],
    ["Measurements for replay", audit.task_windows], ["Tasks with early usage profiles", audit.task_profiles],
  ];
  const records = {
    "sampled_jobs.csv": ["Selected jobs", "The identifiers for the project’s job sample."],
    "sampled_machine_ids.csv": ["Selected machines", "The machines that hosted sampled jobs."],
    "collection_events_s.csv": ["Job events", "When jobs arrived, were first scheduled, or ended."],
    "instance_events_s.csv": ["Task events", "Task starts, placement changes, stops, and resource requests."],
    "instance_usage_s.csv": ["Task usage", "CPU and memory measured during short windows."],
    "machine_events_s.csv": ["Machine events", "When machines joined, left, or changed capacity."],
    "machine_attributes_s.csv": ["Machine attributes", "Machine labels and settings as they changed."],
  };
  main.innerHTML = hero("Google Borg · May 2019", "What exactly did Google record?",
    "A trace is a time-stamped record of what happened. Google’s public trace covers eight Borg cells, or pools of machines, during May 2019. Team 32 analyzed sampled exports from Google BigQuery.")
    + '<section class="panel dataset-card">' + panelHead("Follow one job through the trace", "Imagine a job that processes many files in parallel.")
    + hierarchy()
    + '<p>The job arrives with settings such as priority. It launches tasks, and Borg assigns each runnable task to a machine. While a task runs, the trace records how much CPU and memory it used in each observed interval, often five minutes.</p>'
    + '<p>A single job can therefore have many task events and usage measurements. A task can also move or restart. We count a job once for job-level questions and follow individual windows when testing a reservation rule.</p></section>'
    + '<section class="panel flow-panel">' + panelHead("Which records did we use?", "Counts below are rows in the input exports. The same job or machine can appear in many event rows.")
    + '<dl class="record-list">' + data.exports.map(row => '<div><dt>' + escape(records[row.file][0])
      + '</dt><dd>' + escape(records[row.file][1]) + '</dd><dd><strong>' + integer(row.rows) + '</strong> rows</dd></div>').join("")
    + '</dl><p class="note">Usage measurements cover a smaller sample, with telemetry for 1,533 jobs. The association and prediction analyses use the broader job sample. The clustering and replay analyses need measured usage.</p></section>'
    + terms("What do the trace labels mean?", [
      ["CPU and RAM", "CPU is processing capacity. RAM is working memory. The published measurements use normalized units, so the figures compare relative quantities."],
      ["Resource request", "The amount a task asks Borg to reserve. Recorded use can be lower or higher than the request. A missing measurement leaves a gap in the history."],
      ["FINISH, KILL, FAIL, and LOST", "FINISH marks normal completion. KILL marks a recorded stop, which can include user or parent-job cancellation. FAIL marks a recorded failure, and LOST means the source termination record was missing."],
      ["Priority and scheduling class", "Recorded settings for relative priority and time sensitivity. An association with these settings can reflect the kinds of jobs that use them."],
    ])
    + '<section class="panel">' + panelHead("How the sample became four experiment inputs", "The right row depends on the question. We used PySpark to process and join the records for the end-semester experiments.")
    + table(["Dataset", "Total", ...Object.values(splitNames)], cohorts.map(([name, row]) =>
      [name, integer(row.rows), ...Object.keys(splitNames).map(split => row.split ? integer(row.split[split]) : "—")]))
    + '<p class="note">We trained on earlier records, selected settings on validation, and checked the results on later test records. This mimics learning from the past and using the result in the future. The job-pattern experiment instead counted patterns across the full job sample.</p></section>'
    + '<div class="method-grid flow-panel">'
    + '<section class="panel"><h2>What we can conclude</h2><p>The trace shows recorded events and average resource use. It supports comparisons within the sample. It gives limited evidence about what caused an ending, peaks inside a usage window, and how applications would react to smaller reservations on real machines.</p></section>'
    + '<section class="panel"><h2>Sources</h2><p><a href="https://github.com/google/cluster-data/blob/master/ClusterData2019.md">Google’s 2019 trace and field documentation</a></p><p><a href="./assets/Team32_Project_Report.pdf">Team 32’s full project report</a></p></section></div>'
    + gallery(data, "methods") + '<p class="overview-library"><a href="#workload">Continue to workload and usage</a></p>';
}

function figures(data) {
  const all = data.figures;
  const phases = [...new Set(all.map(figure => figure.phase))];
  main.innerHTML = hero("Project evidence", "Figure library",
    "Browse the original plots from the report pipeline, the earlier notebook and exports, and the end-semester experiments. Select any image to read it at full size.")
    + '<section class="panel">' + panelHead("Find a figure", "Captions explain what to look for. The source labels distinguish the earlier figures from the final tests.")
    + '<div class="controls">' + select("figure-topic", "Topic", [["all","All topics"], ...Object.keys(topics).map(key => [key, routes[key]])])
    + select("figure-phase", "Source", [["all","All sources"], ...phases.map(phase => [phase,phase])])
    + '<label class="control search" for="figure-query">Search captions<input id="figure-query" type="search" placeholder="e.g. memory"></label></div>'
    + '<p class="note" id="figure-count" role="status"></p></section><section class="gallery" id="figure-results" aria-label="Matching figures"></section>';
  const topic = document.querySelector("#figure-topic");
  const phase = document.querySelector("#figure-phase");
  const query = document.querySelector("#figure-query");
  function update() {
    const term = query.value.trim().toLowerCase();
    const matching = all.filter(figure => (topic.value === "all" || topic.value === figure.section)
      && (phase.value === "all" || phase.value === figure.phase)
      && (figure.title + " " + figure.caption).toLowerCase().includes(term));
    document.querySelector("#figure-count").textContent = integer(matching.length) + " of " + integer(all.length) + " figures";
    document.querySelector("#figure-results").innerHTML = matching.length
      ? figureCards(matching) : '<p class="note">No figures match these filters.</p>';
  }
  for (const control of [topic, phase, query]) control.addEventListener("input", update);
  update();
}

const views = { overview, methods, workload, association, classification, clustering, reservations, figures };

async function start() {
  const response = await fetch("./results.json");
  if (!response.ok) throw new Error("Results request returned " + response.status);
  const data = await response.json();
  setupFigureViewer(main, data.figures);
  let current;
  function render() {
    const hash = location.hash.slice(1);
    if (hash === "main-content" && current) return;
    const route = Object.hasOwn(views, hash) ? hash : "overview";
    if (route === current) return;
    views[route](data);
    breadcrumb.textContent = routes[route];
    document.title = routes[route] + " · Borg Workload Explorer";
    document.querySelectorAll("nav a").forEach(link => {
      if (link.hash === "#" + route) link.setAttribute("aria-current", "page");
      else link.removeAttribute("aria-current");
    });
    if (current) main.focus({ preventScroll: true });
    window.scrollTo(0, 0);
    current = route;
  }
  render();
  window.addEventListener("hashchange", render);
}

start().catch(error => {
  console.error(error);
  main.innerHTML = '<p class="error" role="alert">The dashboard could not load its results. Serve the built dashboard folder over HTTP and reload.</p>';
});

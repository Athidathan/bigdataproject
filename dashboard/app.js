const main = document.querySelector("main");
const breadcrumb = document.querySelector("#breadcrumb");
const formatInteger = new Intl.NumberFormat("en-US");
const integer = value => formatInteger.format(value);
const decimal = (value, places = 3) => value == null ? "—" : value.toFixed(places);
const percent = (value, places = 2) => value == null ? "—" : decimal(value * 100, places) + "%";
const points = value => (value > 0 ? "+" : "") + decimal(value * 100) + " pp";
const escape = value => String(value).replace(/[&<>"']/g, character => ({
  "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
})[character]);

const routes = {
  overview: "Overview",
  association: "Association mining",
  classification: "Job classification",
  clustering: "Task clustering",
  reservations: "Reservation replay",
  methods: "Data & methods",
};
const policyNames = {
  original: "Original requests",
  fixed_75pct: "75% of request",
  fixed_trailing_p95: "Trailing p95 · 25%",
  ga_selected: "GA-selected",
};
const featureNames = {
  priority: "Priority",
  scheduling_class: "Scheduling class",
  scheduler: "Scheduler code",
  vertical_scaling: "Vertical scaling code",
  is_child_job: "Has parent",
  has_machine_limit: "Has machine limit",
};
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
      + '><th scope="row"' + (headers[0] === "Items" ? ' class="items"' : '') + '>' + escape(row[0]) + "</th>" + row.slice(1).map(value =>
        '<td' + (String(value).length > 30 ? ' class="items"' : '') + '>' + escape(value) + "</td>").join("")
      + "</tr>").join("") + "</tbody></table></div>";
}

function readout(entries) {
  return '<dl class="readout">' + entries.map(([label, value]) => "<div><dt>" + label
    + "</dt><dd>" + value + "</dd></div>").join("") + "</dl>";
}

function evidence(file, label, description) {
  return '<details class="evidence"><summary>' + label + '</summary><figure><a href="./assets/'
    + file + '" target="_blank" rel="noopener"><img loading="lazy" src="./assets/' + file
    + '" alt="' + escape(description) + '"></a><figcaption>' + description + '</figcaption></figure></details>';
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
  const label = excess ? "Extra exceedance vs. original" : "Request-seconds saved";
  const controls = '<div class="segments" role="group" aria-label="Chart metric">'
    + [["savings", "Savings"], ["exceedance", "Exceedance"]].map(([value, name]) =>
      '<button type="button" data-chart="' + value + '" aria-pressed="' + (mode === value) + '">' + name + "</button>").join("")
    + '</div>';
  const suffix = excess ? "Percentage-point change in the fraction of windows above request."
    : "Relative to the original duration-weighted requests.";
  target.innerHTML = panelHead(label, integer(rows[0].windows) + " replayed task windows", controls)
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
  const modelName = data.classification.selected;
  const metrics = data.classification.test[modelName].metrics;
  const best = data.optimization.test.find(row => row.name === "ga_selected");
  const experiment = (route, title, detail) => '<a class="experiment" href="#' + route
    + '"><span class="nav-icon ' + route + '-icon" aria-hidden="true"></span><h3>' + title
    + '</h3><p>' + detail + '</p></a>';
  main.innerHTML = hero("Google Borg · May 2019", "Borg Workload Explorer",
    "Explore job outcomes, workload patterns, and how much CPU and RAM the scheduler could reclaim in a historical replay.")
    + '<dl class="stats">'
    + stat("Sampled jobs", integer(data.association.basket_count), "Association mining population")
    + stat("Job outcome macro-F1", decimal(metrics.macro_f1), "MLP · " + integer(metrics.rows) + " held-out jobs")
    + stat("CPU reservation saved", percent(best.cpu_savings), "Selected policy · held-out replay")
    + stat("RAM reservation saved", percent(best.mem_savings), "Selected policy · held-out replay", true)
    + '</dl><div class="split"><section class="panel" id="policy-chart"></section>'
    + '<section class="panel policy"><p class="eyebrow">Selected reservation policy</p><h2>Size to recent demand</h2>'
    + '<dl class="policy-steps"><div><dt>Completed windows</dt><dd>' + integer(best.lookback)
    + '</dd></div><div><dt>Usage percentile</dt><dd>p' + integer(best.percentile)
    + '</dd></div><div><dt>CPU / RAM headroom</dt><dd>+' + best.cpu_headroom_pct + '% / +'
    + best.mem_headroom_pct + '%</dd></div></dl><p class="note">Keeps the original request during warm-up and caps recommendations at the request.</p>'
    + '<a class="soft-link" href="#reservations">Inspect the replay</a></section></div>'
    + '<div class="section-head"><h2>Explore the experiments</h2></div><div class="experiments">'
    + experiment("association", "Association mining", "Compare ECLAT and FP-Growth, then browse frequent job configurations.")
    + experiment("classification", "Job classification", "Compare held-out model scores and inspect a correct and an incorrect prediction.")
    + experiment("clustering", "Task clustering", "Explore early-usage profiles and the stability of the fitted clusters.")
    + '</div>';
  policyChart(document.querySelector("#policy-chart"), data.optimization.test, "savings");
}

function association(data) {
  const { benchmark, itemsets, outcome_rule: rule, uncapped_10pct: uncapped, basket_count: total } = data.association;
  const supportOptions = benchmark.map(row => [Math.round(row.min_support * 100), percent(row.min_support, 0)]);
  main.innerHTML = hero("End semester · PySpark", "Association mining",
    "ECLAT intersects sets of job IDs to count co-occurring attributes. Spark FP-Growth provides the comparison on the same baskets.")
    + '<div class="split"><section class="panel" id="association-chart"></section>'
    + '<section class="panel">' + panelHead("Outcome rule", "Highest lift among eligible KILL or FAIL rules")
    + '<p class="rule">' + rule.antecedent.map(escape).join(" + ") + ' → ' + escape(rule.consequent) + '</p>'
    + readout([["Support", percent(rule.support)], ["Confidence", percent(rule.confidence)], ["Lift", decimal(rule.lift, 2) + "×"]])
    + '<p class="note">' + integer(rule.joint_count) + ' of ' + integer(rule.antecedent_count)
    + ' matching jobs ended in KILL. The overall KILL share was ' + percent(rule.consequent_prevalence)
    + ' across ' + integer(total) + ' baskets. This is a retrospective association.</p></section></div>'
    + '<section class="panel">' + panelHead("Frequent itemset explorer", "Sorted by the number of matching job baskets.")
    + '<div class="controls">' + select("support", "Minimum support", supportOptions, 1)
    + select("length", "Itemset length", [["all","All lengths"],[1,"One item"],[2,"Two items"],[3,"Three items"]])
    + '<label class="control search" for="pattern-query">Search attributes<input type="search" id="pattern-query" placeholder="e.g. HighCPU"></label></div>'
    + '<div id="itemset-results"></div><div class="pagination"><small id="itemset-count" role="status"></small>'
    + '<div><button class="button" type="button" id="previous">Previous</button><button class="button" type="button" id="next">Next</button></div></div>'
    + '</section>';

  const chart = document.querySelector("#association-chart");
  chart.innerHTML = panelHead("Frequent patterns by support", "Itemsets of length one to three")
    + bars(benchmark.map(row => ({ label: percent(row.min_support, 0), values: [row.itemsets] })), ["Itemsets"], integer)
    + '<p class="note chart-foot">ECLAT and FP-Growth agreed on every integer support at all four thresholds. At 10% support, removing the length cap yielded '
    + integer(uncapped.itemsets) + " itemsets, including " + integer(uncapped.closed) + " closed and "
    + integer(uncapped.maximal) + " maximal sets.</p>";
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
      && items.join(" ").toLowerCase().includes(term)).sort((a, b) => b[1] - a[1]);
    const start = page * perPage;
    const rows = filtered.slice(start, start + perPage);
    document.querySelector("#itemset-results").innerHTML = rows.length
      ? table(["Items", "Job count", "Support"], rows.map(([items, count]) => [items.join(" · "), integer(count), percent(count / total)]))
      : '<p class="note">No itemsets match these filters.</p>';
    document.querySelector("#itemset-count").textContent = rows.length
      ? integer(start + 1) + "–" + integer(start + rows.length) + " of " + integer(filtered.length) + " itemsets" : "0 itemsets";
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
  const modelOptions = Object.keys(model.validation).map(name => [name, name]);
  main.innerHTML = hero("End semester · PySpark", "Job classification",
    "Predict FINISH versus NON_FINISH from six submission-time fields. NON_FINISH combines recorded KILL and FAIL outcomes.")
    + '<div class="split"><section class="panel">'
    + panelHead("Compare classifiers", "Macro-F1 weights the two classes equally.")
    + '<div class="controls">' + select("class-split", "Evaluation split", [["test","Held-out test"],["validation","Validation"]])
    + select("user-group", "User group", [["all","All jobs"],["seen","Seen in training"],["unseen","Unseen in training"]])
    + '</div><div id="class-comparison"></div></section><section class="panel">'
    + panelHead("Confusion matrix", "Rows are observed outcomes and columns are predictions.")
    + select("class-model", "Classifier", modelOptions, model.selected)
    + '<div id="confusion"></div></section></div>'
    + '<section class="panel">' + panelHead("Inspect a saved prediction", "Two jobs scored by the selected neural classifier")
    + '<div class="controls">' + select("prediction-case", "Example", [["first_correct_positive","Correct NON_FINISH"],["first_misclassified","Mistaken FINISH"]])
    + select("prediction-sensitivity", "Priority", [["observed","200 · observed"],["alternate","119 · sensitivity replay"]])
    + '</div><div id="prediction-detail"></div>'
    + evidence("prediction_screenshot.png", "View scoring screenshot", "Spark scoring output for the two recorded examples and their priority sensitivity.") + '</section>';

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
        name, decimal(metrics.macro_f1), percent(metrics.accuracy), decimal(metrics.roc_auc), decimal(metrics.average_precision),
      ]), integer(picked.rows) + " jobs · " + percent(picked.positive_prevalence, 1) + " NON_FINISH", rows.findIndex(([name]) => name === picker.value))
      + (group.value === "unseen" ? '<p class="note">Only ' + integer(picked.rows) + ' held-out jobs belong to unseen users.</p>' : "");
    document.querySelector("#confusion").innerHTML = table(["Actual", "FINISH", "NON_FINISH"],
      picked.confusion_matrix.map((row, index) => [index ? "NON_FINISH" : "FINISH", ...row.map(integer)]))
      + '<p class="note">FINISH recall <strong>' + percent(picked.per_class.FINISH.recall)
      + '</strong> · NON_FINISH recall <strong>' + percent(picked.per_class.NON_FINISH.recall) + '</strong></p>';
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
      '<p class="note"><strong>Job ' + escape(saved.collection_id) + '</strong> · Recorded ' + escape(saved.observed_outcome)
      + ' · Predicted ' + escape(prediction) + '</p>'
      + readout([["FINISH score", percent(scores.FINISH)], ["NON_FINISH score", percent(scores.NON_FINISH)],
        ["Score change", alternate ? points(replay.change_in_non_finish_score) : "—"]])
      + table(["Submission input", "Value"], Object.entries(inputs).map(([key,value]) => [featureNames[key], value]))
      + '<p class="note">Scores come from the saved model runs. The sensitivity replay changes only priority and measures the model’s response to that input.</p>';
  }
  example.addEventListener("change", showPrediction);
  sensitivity.addEventListener("change", showPrediction);
  showPrediction();
}

function clustering(data) {
  const { profiles, test, selected, validation, splits } = data.clustering;
  main.innerHTML = hero("End semester · PySpark", "Task clustering",
    "Group workloads using the mean and variability of CPU and RAM usage relative to request in the first three completed windows.")
    + '<dl class="stats">' + stat("Training profiles", integer(splits.train.rows), "Chronological split")
    + stat("Validation profiles", integer(splits.validation.rows), "Used to select the fit")
    + stat("Held-out profiles", integer(test.rows), test.assigned_clusters + " occupied clusters")
    + stat("Test silhouette", decimal(test.silhouette), selected.algorithm + " · k = " + selected.k, true)
    + '</dl><div class="split even"><section class="panel">'
    + panelHead("Held-out cluster profiles", "Cluster IDs come from the selected K-means fit.")
    + select("profile-view", "Show", [["test_rows","Number of profiles"],["test_median_cpu_ratio_mean","Median CPU use / request"],["test_median_mem_ratio_mean","Median RAM use / request"]])
    + '<div id="profile-chart"></div></section><section class="panel">'
    + panelHead("Cluster centers", "Center values use the original use-to-request ratio scale.")
    + table(["Cluster", "Test rows", "CPU center", "RAM center"], profiles.map(row => [
      row.cluster, integer(row.test_rows), decimal(row.training_center_cpu_ratio_mean, 2), decimal(row.training_center_mem_ratio_mean, 2),
    ])) + '<p class="note">Cluster 1 was fitted on training data and had zero held-out profiles.</p></section></div>'
    + '<section class="panel">' + panelHead("Validation model comparison", "Mean silhouette across seeds selected the algorithm and cluster count.")
    + table(["Algorithm", "k", "Mean silhouette", "Seed SD", "Pairwise ARI"], validation.map(row => [
      row.algorithm, row.k, decimal(row.mean_validation_silhouette), decimal(row.sd_validation_silhouette), decimal(row.mean_validation_pairwise_ari),
    ]), "", validation.findIndex(row => row.algorithm === selected.algorithm && row.k === selected.k))
    + '<p class="note">Two jobs supplied 916 of the 918 validation task profiles. These scores describe the sampled workloads, and the concentration limits generalization across jobs.</p>'
    + evidence("cluster_evidence.png", "View clustering evidence", "Validation stability, selected centers and held-out cluster occupancy.") + '</section>';
  const metric = document.querySelector("#profile-view");
  function update() {
    const isCount = metric.value === "test_rows";
    document.querySelector("#profile-chart").innerHTML = bars(profiles.map(row => ({ label: "Cluster " + row.cluster, values: [row[metric.value]] })),
        [metric.selectedOptions[0].text], isCount ? integer : value => decimal(value, 2) + (value == null ? "" : "×"));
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
  main.innerHTML = hero("End semester · Chronological replay", "Reservation replay",
    "Compare resource reservations against observed window-average demand. A policy stays within budget when each resource adds at most one percentage point of exceedance.")
    + '<div class="split"><section class="panel" id="policy-chart"></section><section class="panel">'
    + panelHead("Held-out policy trade-off", "Genetic search selected six completed windows, p95 and 10% headroom per resource.")
    + readout([["Extra CPU", points(selected.cpu_excess_rate)],["Extra RAM", points(selected.mem_excess_rate)],["Warm-up", percent(selected.warmup_rate, 1)]])
    + '<p class="note">Original requests were exceeded in ' + percent(original.cpu_exceedance_rate)
    + ' of CPU windows and ' + percent(original.mem_exceedance_rate)
    + ' of RAM windows. During warm-up, the replay keeps the original request.</p>'
    + evidence("task_timeline.png", "View task timeline", "Observed use, original requests and tested policy reservations over the illustrated task episode.") + '</section></div>'
    + '<section class="panel">' + panelHead("Validation search grid", integer(optimization.feasible_candidates) + " of "
      + integer(optimization.candidate_count) + " settings met the exceedance budget on validation.")
    + '<div class="controls">' + select("lookback", "Completed windows", lookbacks.map(value => [value, value]), selected.lookback)
    + select("percentile", "Usage percentile", percentiles.map(value => [value, "p" + value]), selected.percentile)
    + select("feasible", "Exceedance budget", [["all","All settings"],["yes","Within budget"],["no","Over budget"]])
    + '</div><div id="policy-grid"></div><p class="note">Savings and extra exceedance use the validation windows here. The selected result above uses later held-out windows.</p></section>';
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
      ? table(["CPU / RAM headroom", "CPU saved", "RAM saved", "Extra CPU", "Extra RAM", "Budget"], rows.map(row => [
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
    ["Job baskets", audit.job_baskets], ["Job examples", audit.job_examples],
    ["Task windows", audit.task_windows], ["Task profiles", audit.task_profiles],
  ];
  main.innerHTML = hero("Project methodology", "Data &amp; methods",
    "Team 32 used sampled job events, task events, and resource measurements from Google’s May 2019 Borg trace.")
    + '<div class="split even"><section class="panel">'
    + panelHead("Midsemester resource slack", "The difference between requested and mean observed use.")
    + bars([{label:"CPU",values:[data.midsem[0] / 100]},{label:"RAM",values:[data.midsem[1] / 100]}], ["Slack"], percent, 1)
    + '<p class="note">This calculation summarizes the original task sample. The reservation replay estimates savings using observations available at the decision time.</p></section>'
    + '<section class="panel">' + panelHead("End-semester cohorts", "Each experiment uses its own unit of analysis.")
    + table(["Dataset", "Total", ...Object.values(splitNames)], cohorts.map(([name, row]) =>
      [name, integer(row.rows), ...Object.keys(splitNames).map(split => row.split ? integer(row.split[split]) : "—")]))
    + '<p class="note">Job baskets use the full descriptive cohort. The three predictive or replay experiments use chronological splits.</p></section></div>'
    + '<div class="method-grid">'
    + '<section class="panel"><h2>Reading the outcomes</h2><p>NON_FINISH includes KILL and FAIL. A high score predicts the recorded outcome class. Its raw value has no separate calibration assessment.</p></section>'
    + '<section class="panel"><h2>Reading the replay</h2><p>Savings are normalized request-seconds. Exceedance means average use in a window was above the request. Replay holds measured usage fixed across policies.</p></section>'
    + '<section class="panel"><h2>Trace documentation</h2><p>The upstream documentation describes the public trace and the schema for collections, instances, and resource usage.</p><p><a href="https://github.com/google/cluster-data/blob/master/ClusterData2019.md">Google cluster traces v3</a></p></section>'
    + '<section class="panel"><h2>Full project report</h2><p>The integrated LaTeX report contains the methods, evaluation, and the original midsemester submission in the appendix.</p><p><a href="./assets/Team32_Project_Report.pdf">Open the project PDF</a></p></section></div>';
}

const views = { overview, association, classification, clustering, reservations, methods };

async function start() {
  const response = await fetch("./results.json");
  if (!response.ok) throw new Error("Results request returned " + response.status);
  const data = await response.json();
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

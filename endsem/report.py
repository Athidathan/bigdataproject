"""Render Part II from run artifacts and append it to the original midsemester PDF."""

import html
import json
import os
from pathlib import Path
from playwright.sync_api import sync_playwright
import pyarrow.parquet as pq
from pypdf import PdfReader, PdfWriter
from .contracts import ROOT


def table(headers, rows):
    cell = lambda v: html.escape(str(v))
    return (
        "<table><thead><tr>"
        + "".join("<th>" + cell(v) + "</th>" for v in headers)
        + "</tr></thead><tbody>"
        + "".join(
            "<tr>" + "".join("<td>" + cell(v) + "</td>" for v in row) + "</tr>"
            for row in rows
        )
        + "</tbody></table>"
    )


def pct(value):
    return "—" if value is None else f"{100 * value:.2f}%"


def num(value):
    return "—" if value is None else f"{value:.3f}"


def page(title, text):
    return f"<section><header>CS5002 / Team 32 &nbsp; · &nbsp; End-semester investigation</header><h1>{title}</h1>{text}</section>"


def image(path):
    return f'<img src="{path}">'


def build(base):
    load = lambda name: json.loads((base / name).read_text(encoding="utf-8"))
    a, c, k, o = [
        load(n + "/summary.json")
        for n in ["association", "classification", "clustering", "optimization"]
    ]
    audit = load("data/audit.json")
    n = lambda name: f"{audit[name]['rows']:,}"
    pages = [
        page(
            "Part II · Borg workload mining with PySpark",
            f"""
    <p class="deck">How well can we predict a job’s recorded ending at submission? How much reservation can a task give back while still covering demand in later windows?</p>
    <p>Part I is the original midsemester submission. Its strongest classifiers used a random job split and features derived from complete histories. Its policy estimate used each task’s lifetime average. Here each predictive decision uses information available when that decision would be made.</p>
    {table(["Mining task", "Midsemester", "End-semester"], [["Recurring job patterns", "Apriori and FP-Growth", "Vertical ECLAT and condensed patterns"], ["Job outcome", "Trees, Bayes, k-NN and ensembles", "Neural network with backpropagation"], ["Workload grouping", "Priority bins and a utilization flag", "Partitional and divisive clustering"], ["Resource policy", "Half the observed slack", "Chronological replay and genetic search"]])}
    <h2>From trace to experiment</h2><p>Seven BigQuery exports describe the sampled Borg workload. Spark rebuilt {n("job_baskets")} descriptive baskets using the submitted bins. The classifier uses {n("job_examples")} jobs with an observed submission and terminal outcome. The replay aligns {n("task_windows")} windows with requests already observed for their task. Clustering uses {n("task_profiles")} first qualifying task profiles.</p>
    <p>The computational experiments ran locally on four Spark worker threads. Python supplies the orchestration, independent metric checks and figures. The project uses the published May 2019 Google cluster-usage trace and the same local exports as Part I.</p>""",
        )
    ]
    bench = a["benchmark"]
    comp = a["uncapped_10pct"]
    r = a["outcome_rule"]
    pages.append(
        page(
            "Recurring patterns in jobs",
            f"""
    <p>Each sampled job contributes one basket. ECLAT indexes each attribute by the set of jobs that contain it. Intersecting those sets counts the jobs that satisfy a combination. Spark distributes the search across prefixes.</p>
    {table(["Support", "Minimum jobs", "Itemsets, length ≤ 3", "ECLAT (s)", "FP-Growth (s)"], [[pct(x["min_support"]), x["min_support_count"], x["itemsets"], f"{x["eclat_seconds"]:.2f}", f"{x["fp_growth_seconds"]:.2f}"] for x in bench])}
    <p>Integer support counts and itemset membership agreed at every threshold. Each time is one run on cached baskets. ECLAT stops at length three in the benchmark. Spark FP-Growth mines all lengths and filters the results afterward, which affects the timing comparison.</p>
    <h2>What changes when we keep only condensed patterns?</h2><p>At 10% support, an uncapped search yielded <b>{comp["itemsets"]:,} frequent patterns</b>. Of those, {comp["closed"]:,} were closed and {comp["maximal"]:,} maximal. Closed patterns retain the information needed to reconstruct frequent support counts. Maximal patterns identify the outer boundary of the frequent sets.</p>
    <h2>An observed rule</h2><p>Among {r["antecedent_count"]:,} baskets with {" and ".join(r["antecedent"])}, {r["joint_count"]:,} also contained {r["consequent"]}. Support was {pct(r["support"])}, confidence {pct(r["confidence"])}, and lift {r["lift"]:.2f}. The outcome occurred in {pct(r["consequent_prevalence"])} of all baskets, so high background prevalence accounts for some of the confidence. These are descriptive associations.</p>""",
        )
    )
    model = c["selected_mlp"]
    scores = c["test"][model]["metrics"]
    seen = c["test"][model]["by_user"]
    p = c["examples"]["first_correct_positive"]
    err = c["examples"]["first_misclassified"]
    mapping = [
        ["Train", audit["job_examples"]["split"]["train"]],
        ["Validation", audit["job_examples"]["split"]["validation"]],
        ["Test", audit["job_examples"]["split"]["test"]],
    ]
    pages.append(
        page(
            "Job outcomes at submission",
            f"""
    <p>Submit-time priority, scheduling class, scheduler, vertical scaling, parent presence and machine-limit status form the inputs. Train-only encoding scales priority and encodes categories. Submitter identifiers are reserved for the seen/unseen analysis. Labels are FINISH versus KILL, FAIL or LOST. An intentional cancellation can be a normal part of a parent–worker lifecycle.</p>
    <p>Jobs are ordered by their first in-trace submission. Training and validation require the outcome to be known before the next period. The three periods contain {mapping[0][1]:,}, {mapping[1][1]:,} and {mapping[2][1]:,} jobs. The model selection criterion is validation macro-F1. Networks with one hidden layer of 8 or 16 units were tested alongside a majority baseline, Gini tree and Gaussian Naïve Bayes.</p>
    {table(["Held-out model", "Accuracy", "Macro-F1", "ROC-AUC", "PR-AUC", "Specificity"], [[name, pct(v["metrics"]["accuracy"]), num(v["metrics"]["macro_f1"]), num(v["metrics"]["roc_auc"]), num(v["metrics"]["pr_auc"]), num(v["metrics"]["specificity"])] for name, v in c["test"].items()])}
    <h2>Selected network · {model}</h2>
    {table(["Actual class", "Predicted FINISH", "Predicted other"], [["FINISH", *scores["confusion_matrix"][0]], ["Other", *scores["confusion_matrix"][1]]])}
    {table(["Class", "Precision", "Recall", "F1", "Jobs"], [[name, num(v["precision"]), num(v["recall"]), num(v["f1"]), v["support"]] for name, v in scores["per_class"].items()])}
    <p>Non-FINISH prevalence was {pct(scores["positive_prevalence"])}. The network’s macro-F1 was {num(seen["seen"]["macro_f1"])} on {seen["seen"]["rows"]:,} jobs from familiar submitters and {num(seen["unseen"]["macro_f1"])} on {seen["unseen"]["rows"]:,} jobs from unseen submitters. Only {seen["unseen"]["rows"]} held-out jobs had unseen submitters. That subgroup is too small for a precise estimate of transfer to new users.</p>""",
        )
    )
    sens = c["one_feature_sensitivity"]
    st = sens[0] if sens else None
    sensitivity = (
        f"For job {st['collection_id']}, changing {st['feature']} from {st['from_value']:g} to {st['to_value']:g} moved the NON_FINISH score from {st['original_scores']['NON_FINISH']:.3f} to {st['changed_scores']['NON_FINISH']:.3f}. This is sensitivity of the fitted network to a single input."
        if st
        else "No supported one-feature alternative was available."
    )
    pages.append(
        page(
            "An individual prediction",
            f"""
    {image("prediction_screenshot.png")}
    <p class="caption">Screenshot of the full-run classification output. Case selection uses submission time followed by job ID.</p>
    <p>Job <b>{p["collection_id"]}</b> had {", ".join(f"{x} = {v:g}" for x, v in p["features"].items())}. The network assigned NON_FINISH a score of {p["scores"]["NON_FINISH"]:.3f}. Its recorded ending was {p["observed_outcome"]}. The binary score covers all three non-FINISH endings together.</p>
    <p>{sensitivity}</p><p>{("For comparison, job " + str(err["collection_id"]) + " was predicted " + err["prediction"] + " and recorded " + err["observed_outcome"] + ".") if err else "Every held-out job was classified correctly."}</p>""",
        )
    )
    cs = k["selected"]
    cm = k["test"]
    grid = next(
        row
        for row in k["validation_grid"]
        if row["algorithm"] == cs["algorithm"] and row["k"] == cs["k"]
    )
    cross = k["retrospective"]["test_crosstab"]
    pages.append(
        page(
            "Early task profiles",
            f"""
    <p>For each task, take the first three adjacent completed windows of its first eligible episode. Compute mean and variability of observed CPU/request and RAM/request. Fit scaling on training profiles. Fit K-Means and Bisecting K-Means at k = 2–6 with three initial seeds. Validation silhouette measures separation. Adjusted Rand agreement measures reproducibility across seeds.</p>
    {image("clustering/cluster_evidence.png")}
    <p>The selected {cs["algorithm"]} model used k = {cs["k"]} and seed {cs["seed"]}. Its validation silhouette was {num(cs["validation_silhouette"])}. Mean validation adjusted Rand agreement across seeds was {num(grid["mean_validation_pairwise_ari"])}. Held-out tasks occupied {cm["assigned_clusters"]} of the {cs["k"]} fitted clusters. Test silhouette was {num(cm["silhouette"])}, and the sum of squared distances to assigned centers was {num(cm["wssse"])}.</p>
    {table(["Cluster", "Test tasks", "Center CPU/request", "Center RAM/request", "Nearest actual task (job / index)"], [[q["cluster"], q["test_rows"], num(q["training_center_original"]["cpu_ratio_mean"]), num(q["training_center_original"]["mem_ratio_mean"]), f"{q["nearest_real_task"]["collection_id"]} / {q["nearest_real_task"]["instance_index"]}"] for q in k["profiles"]])}
    <p class="caption">Cluster centers are in original ratio units. Representative tasks minimize distance in the scaled feature space. For a cluster with zero test rows, the table gives a training representative. The midsem flag combines CPU and RAM. In cluster {cross[0]["cluster"]}, {cross[0]["cpu_only"]} tasks triggered it for CPU alone, {cross[0]["ram_only"]} for RAM alone, and {cross[0]["both"]} for both. The flag uses full-history usage; the cluster assignment used only three early windows.</p>""",
        )
    )
    obs = o["test"]
    sel = o["selection"]
    win = obs[-1]
    original = obs[0]
    pages.append(
        page(
            "Replaying a reservation policy",
            f"""
    <p>For each resource, predict the next reservation from prior completed windows. Cap the result at the known request and use that request during warm-up. Reset history across episode, machine, gap or split boundaries. Policies are compared on identical observed windows.</p>
    <p>Eight chromosome bits encode four lookbacks, four percentiles and four headrooms per resource. Spark scores all 256 candidates on validation. Three GA searches use tournament selection, crossover (0.8), mutation (1/8 per bit), one elite, 24 candidates per generation and 20 generations. The objective averages CPU and RAM request-second savings. Each resource can add at most one percentage point to the original window exceedance rate.</p>
    {table(["Test policy", "CPU saved", "RAM saved", "CPU exceeds", "RAM exceeds", "Warm-up"], [[v["name"], pct(v["cpu_savings"]), pct(v["mem_savings"]), pct(v["cpu_exceedance_rate"]), pct(v["mem_exceedance_rate"]), pct(v["warmup_rate"])] for v in obs])}
    <p>Validation covered {o["validation_windows"]:,} windows. {o["feasible_candidates"]} candidates met both constraints. The selected lookback was {sel["lookback"]} windows at percentile {sel["percentile"]}, with {sel["cpu_headroom_pct"]}% CPU and {sel["mem_headroom_pct"]}% RAM headroom. Validation objective gap to exhaustive search was {o["validation_objective_gap"] * 100:.3f} percentage points.</p>
    <p>Across {o["test_windows"]:,} later windows, the selected policy saved <b>{pct(win["cpu_savings"])} CPU</b> and <b>{pct(win["mem_savings"])} RAM</b>. Additional exceedance rates were {win["cpu_excess_rate"] * 100:.3f} and {win["mem_excess_rate"] * 100:.3f} percentage points. Mean positive exceedance magnitudes were {win["cpu_mean_positive_exceedance"]:.6f} CPU and {win["mem_mean_positive_exceedance"]:.6f} RAM in normalized units.</p>""",
        )
    )
    pages.append(
        page(
            "What the trace can support",
            f"""
    {image("optimization/task_timeline.png")}
    <p class="caption">The timeline shows held-out observed demand and recommendations in normalized trace units. Gaps and warm-up matter for how soon a policy can release reservations.</p>
    <p>The midsemester estimate compared maximum task requests with full-history means. The end-semester result compares chronological, duration-weighted reservations on retrospectively eligible stable windows. Whether an interval contained a state transition becomes known after it ends. The reservation itself uses only earlier completed observations and the request known at the start. Short spikes inside a window and the response of real workloads to tighter limits remain unmeasured. Machine-level placement and simultaneous capacity also affect how much released reservation a scheduler could use.</p>
    <h2>Reproducing the experiments</h2>
    <p>From the project root, run <code>python -m endsem.run fixture</code> for the deterministic fixture or <code>python -m endsem.run full</code> for the complete pipeline. Stage manifests record software versions, durations and input hashes. Under <code>endsem_results</code>, each experiment contains its detailed machine-readable results. The cohort audit records temporal cutoffs and retained rows.</p>
    <p class="caption">Sources: Google Cluster-Usage Traces v3 (2019), Team 32 midsemester submission and saved BigQuery exports, course lectures 9–22, Apache Spark ML classification, clustering and frequent-pattern-mining documentation.</p>""",
        )
    )
    profiles = pq.read_table(
        base / "data/task_profiles", columns=["cutoff_time", "collection_id", "split"]
    ).to_pandas()
    validation_jobs = profiles.loc[
        profiles["split"] == "validation", "collection_id"
    ].value_counts()
    tie = profiles.loc[profiles.cutoff_time.eq(audit["profile_boundaries_us"][1])]
    counts = load("contract_verification.json")["outcomes"]
    pages.append(
        page(
            "Cohort and evaluation notes",
            f"""
    <h2>Chronological cohort sizes</h2>
    {table(["Population", "Train", "Validation", "Test"], [[name, *[audit[key]["split"][split_] for split_ in ("train", "validation", "test")]] for name, key in [("Submitted jobs with labels", "job_examples"), ("Task profiles", "task_profiles"), ("Eligible usage windows", "task_windows")]])}
    <p>For job outcomes, all features were observed at submission and each terminal event was known by the end of its split. Of {audit["job_before_boundary_purge"]:,} eligible jobs before this last requirement, {audit["job_before_boundary_purge"] - audit["job_examples"]["rows"]} crossed a split boundary. Tied observation times stayed together. At the validation/test boundary, {len(tie):,} task profiles from {tie.collection_id.nunique():,} collections shared one cutoff. Validation covered {len(validation_jobs)} jobs. The two largest contributed {validation_jobs.iloc[:2].sum():,} of its {validation_jobs.sum():,} task profiles. This measures temporal transfer across tasks, with substantial overlap in their parent workloads.</p>
    {table(["Outcome", "Train", "Validation", "Test"], [[name, *[counts[split_].get(name, 0) for split_ in ("train", "validation", "test")]] for name in ("FINISH", "KILL", "FAIL", "LOST")])}
    <p>Of {audit["usage_raw_rows"]:,} usage rows, {audit["usage_after_interval_checks"]:,} passed interval checks. An independent audit found usage records after teardown. The final replay requires positive known requests, an active scheduling or running-update event, agreement with the placement machine when recorded, and a stable interval. Those and split-boundary checks reduced the final replay to {audit["task_windows"]["rows"]:,} rows. The policy retained the original request during {pct(win["warmup_rate"])} of test windows.</p>
    <h2>Verification</h2><p>Exact support parity checks cover every itemset at each benchmark threshold. The chronological inputs have unique job and task keys at their declared grains. All {n("task_profiles")} early profiles were reconstructed independently from the retained windows. The frozen genetic-search candidate and the exhaustive optimum were scored against the same validation grid. Per-job predictions, per-cluster assignments and policy replay metrics accompany the submission.</p>""",
        )
    )
    css = """@page{size:A4;margin:0}*{box-sizing:border-box}body{margin:0;color:#1e2930;font:11pt/1.48 'Segoe UI',Arial,sans-serif}section{width:210mm;height:297mm;padding:17mm 19mm;break-after:page}section:last-child{break-after:auto}header{font-size:10pt;color:#386158;border-bottom:1px solid #98b4ac;padding-bottom:3mm}h1{font-size:24pt;line-height:1.08;letter-spacing:-.7pt;color:#143b35;margin:7mm 0 5mm}h2{font-size:15pt;color:#244b43;margin:5mm 0 2mm}.deck{font-size:14pt}p{margin:3mm 0}table{border-collapse:collapse;width:100%;font-size:9.4pt;margin:4mm 0}th,td{padding:2mm 2.2mm;text-align:left;border-bottom:1px solid #dbe4df}th{background:#e5efeb}img{display:block;width:100%;max-height:100mm;object-fit:contain;margin:3mm 0}.caption{font-size:9pt;color:#4a605a}code{font-size:9pt}"""
    path = base / "endsem_report.html"
    path.write_text(
        '<!doctype html><html lang="en"><meta charset="utf-8"><title>Borg workload mining and right-sizing</title><style>'
        + css
        + "</style>"
        + "".join(pages)
        + "</html>",
        encoding="utf-8",
    )
    with sync_playwright() as pw:
        chrome = (
            Path(os.environ.get("PROGRAMFILES", "C:/Program Files"))
            / "Google/Chrome/Application/chrome.exe"
        )
        browser = pw.chromium.launch(
            executable_path=str(chrome) if chrome.is_file() else None
        )
        tab = browser.new_page(
            viewport={"width": 1280, "height": 900}, device_scale_factor=1
        )
        tab.goto((base / "classification/executed_output.html").resolve().as_uri())
        tab.locator("main").screenshot(path=base / "prediction_screenshot.png")
        tab.goto(path.resolve().as_uri())
        tab.emulate_media(media="print")
        assert tab.locator("img").evaluate_all(
            "(imgs)=>imgs.every(i=>i.complete && i.naturalWidth>0)"
        )
        sizes = tab.locator("section").evaluate_all(
            "(ss)=>ss.map(s=>[s.clientHeight,s.scrollHeight])"
        )
        if any(full > box + 2 for box, full in sizes):
            raise ValueError(f"Report page overflow {sizes}")
        part = base / "Part_II_Endsem.pdf"
        tab.pdf(path=part, prefer_css_page_size=True, print_background=True)
        browser.close()
    assert len(PdfReader(part).pages) == len(pages)
    writer = PdfWriter()
    writer.append(
        str(ROOT / "Team32_MidSemreview.pdf"),
        outline_item="Part I · Midsemester submission",
    )
    writer.append(str(part), outline_item="Part II · End-semester experiments")
    writer.add_metadata(
        {
            "/Title": "Borg workload mining and resource right-sizing",
            "/Author": "Team 32",
        }
    )
    dest = base / "Team32_Endsem_Report.pdf"
    writer.write(dest)
    writer.close()
    assert len(PdfReader(dest).pages) == len(
        PdfReader(ROOT / "Team32_MidSemreview.pdf").pages
    ) + len(pages)

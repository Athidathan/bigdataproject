"""
Phase 6: Diagnostic Pattern Mining — Apriori & FP-Growth (KDD Step 5a & Course Phase 6)
Course: CS5002 Theory & CS5004 Lab Practice
Instructor: Dr. B. Sivaselvan

Features:
- Pure Python/NumPy implementation of BOTH Level-wise Apriori & 2-Scan FP-Growth
- Inverted-index set-intersection candidate counting for ultra-fast Apriori
- Benchmarking FP-Growth vs Apriori runtime & memory
- Rule evaluation: Support, Confidence, Lift, Kulczynski, Conviction
- Over-and-above Extension: Sample-Weighted Association Mining (incorporating weight_job)
"""
import sys
import os
import time
from collections import defaultdict
from itertools import combinations
import pandas as pd
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import seaborn as sns
from pathlib import Path

# Ensure UTF-8 output
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

from config import (
    TABLES_DIR, FIGURES_DIR,
    VERTICAL_SCALING_MAP, SCHEDULER_MAP
)

# ----------------------------------------------------------------------
# 1. Ultra-Fast Level-wise Apriori with Inverted Index & Prefix Joining
# ----------------------------------------------------------------------
def run_apriori(transactions, min_support, weights=None, max_len=4):
    """
    Standard Level-wise Apriori with:
    - Prefix join C_k generation
    - Antimonotone pruning
    - Inverted-index posting list set-intersection counting
    """
    n_trans = len(transactions)
    total_weight = n_trans if weights is None else float(np.sum(weights))
    min_count = min_support * total_weight

    # Build Inverted Index (Item -> set of transaction indices)
    postings = defaultdict(set)
    for idx, t in enumerate(transactions):
        for item in t:
            postings[item].add(idx)

    # L1: Frequent 1-itemsets
    current_L = {}
    for item, idx_set in postings.items():
        weight_count = len(idx_set) if weights is None else float(np.sum(weights[list(idx_set)]))
        if weight_count >= min_count:
            current_L[frozenset([item])] = weight_count / total_weight

    all_frequent = dict(current_L)
    k = 2

    while current_L and k <= max_len:
        # Prefix join: sort items alphabetically within itemsets
        sorted_itemsets = sorted([sorted(list(x)) for x in current_L.keys()])
        candidates = set()
        n = len(sorted_itemsets)

        for i in range(n):
            for j in range(i + 1, n):
                # First k-2 items must match
                if sorted_itemsets[i][:k-2] == sorted_itemsets[j][:k-2]:
                    union = frozenset(sorted_itemsets[i] + [sorted_itemsets[j][k-2]])
                    # Antimonotone Pruning: all subsets of size k-1 must be in current_L
                    is_valid = True
                    for sub in combinations(union, k - 1):
                        if frozenset(sub) not in current_L:
                            is_valid = False
                            break
                    if is_valid:
                        candidates.add(union)
                else:
                    break  # Prefix mismatch, move to next i

        if not candidates:
            break

        # Candidate Counting via Inverted Index Intersection
        cand_L = {}
        for cand in candidates:
            # Intersect posting lists
            cand_items = list(cand)
            common_idx = postings[cand_items[0]].copy()
            for item in cand_items[1:]:
                common_idx &= postings[item]
                if not common_idx:
                    break

            if common_idx:
                weight_count = len(common_idx) if weights is None else float(np.sum(weights[list(common_idx)]))
                if weight_count >= min_count:
                    cand_L[cand] = weight_count / total_weight

        current_L = cand_L
        all_frequent.update(current_L)
        k += 1

    return all_frequent


# ----------------------------------------------------------------------
# 2. FP-Growth (Frequent Pattern Tree) Implementation
# ----------------------------------------------------------------------
class FPNode:
    def __init__(self, item, count, parent):
        self.item = item
        self.count = count
        self.parent = parent
        self.children = {}
        self.node_link = None

class FPTree:
    def __init__(self, transactions, min_count, weights=None):
        self.root = FPNode(None, 0, None)
        self.header_table = {}
        self.build_tree(transactions, min_count, weights)

    def build_tree(self, transactions, min_count, weights=None):
        # Pass 1: count items
        item_counts = defaultdict(float)
        for idx, t in enumerate(transactions):
            w = 1.0 if weights is None else float(weights[idx])
            for item in t:
                item_counts[item] += w

        # Filter items meeting min_count
        freq_items = {item: count for item, count in item_counts.items() if count >= min_count}
        if not freq_items:
            return

        # Initialize header table with [count, head_node]
        for item, count in freq_items.items():
            self.header_table[item] = [count, None]

        # Pass 2: insert transactions sorted by descending item frequency
        for idx, t in enumerate(transactions):
            w = 1.0 if weights is None else float(weights[idx])
            filtered = [item for item in t if item in freq_items]
            filtered.sort(key=lambda x: (-freq_items[x], x))

            if filtered:
                self.insert_tree(filtered, self.root, w)

    def insert_tree(self, items, current_node, weight):
        first = items[0]
        if first in current_node.children:
            current_node.children[first].count += weight
        else:
            new_node = FPNode(first, weight, current_node)
            current_node.children[first] = new_node
            # Link into header table
            if self.header_table[first][1] is None:
                self.header_table[first][1] = new_node
            else:
                curr = self.header_table[first][1]
                while curr.node_link is not None:
                    curr = curr.node_link
                curr.node_link = new_node

        if len(items) > 1:
            self.insert_tree(items[1:], current_node.children[first], weight)

def mine_fptree(header_table, min_count, prefix, frequent_itemsets, total_weight, max_len=4):
    if len(prefix) >= max_len:
        return
    # Sort items in header table by ascending frequency
    sorted_items = sorted(header_table.keys(), key=lambda x: header_table[x][0])

    for item in sorted_items:
        new_prefix = prefix | frozenset([item])
        support_count = header_table[item][0]
        frequent_itemsets[new_prefix] = support_count / total_weight

        if len(new_prefix) >= max_len:
            continue

        # Find prefix paths to build conditional pattern base
        cond_pattern_bases = []
        cond_weights = []
        node = header_table[item][1]
        while node is not None:
            prefix_path = []
            parent = node.parent
            while parent is not None and parent.item is not None:
                prefix_path.append(parent.item)
                parent = parent.parent
            if prefix_path:
                cond_pattern_bases.append(prefix_path)
                cond_weights.append(node.count)
            node = node.node_link

        # Build conditional FP-tree
        if cond_pattern_bases:
            cond_tree = FPTree(cond_pattern_bases, min_count, cond_weights)
            if cond_tree.header_table:
                mine_fptree(cond_tree.header_table, min_count, new_prefix, frequent_itemsets, total_weight, max_len)

def run_fpgrowth(transactions, min_support, weights=None, max_len=4):
    total_weight = len(transactions) if weights is None else float(np.sum(weights))
    min_count = min_support * total_weight
    tree = FPTree(transactions, min_count, weights)
    frequent_itemsets = {}
    if tree.header_table:
        mine_fptree(tree.header_table, min_count, frozenset(), frequent_itemsets, total_weight, max_len)
    return frequent_itemsets


# ----------------------------------------------------------------------
# 3. Association Rule Extraction & Multi-Metric Evaluation
# ----------------------------------------------------------------------
def extract_association_rules(frequent_itemsets, min_confidence=0.3, min_lift=1.1):
    rules = []
    for itemset, supp_AB in frequent_itemsets.items():
        if len(itemset) < 2:
            continue
        # Generate all non-empty proper subsets as Antecedent
        for r in range(1, len(itemset)):
            for ante in combinations(itemset, r):
                ante = frozenset(ante)
                conseq = itemset - ante
                supp_A = frequent_itemsets.get(ante, 0.0)
                supp_B = frequent_itemsets.get(conseq, 0.0)

                if supp_A <= 0 or supp_B <= 0:
                    continue

                conf = supp_AB / supp_A
                if conf < min_confidence:
                    continue

                lift = conf / supp_B
                if lift < min_lift:
                    continue

                # Kulczynski = 0.5 * (Conf(A -> B) + Conf(B -> A))
                conf_B_to_A = supp_AB / supp_B
                kulc = 0.5 * (conf + conf_B_to_A)

                # Conviction = (1 - supp_B) / (1 - conf)
                conv = (1.0 - supp_B) / (1.0 - conf) if conf < 0.9999 else 999.0

                rules.append({
                    "Antecedent": " & ".join(sorted(list(ante))),
                    "Consequent": " & ".join(sorted(list(conseq))),
                    "Support": round(supp_AB, 4),
                    "Confidence": round(conf, 4),
                    "Lift": round(lift, 3),
                    "Kulczynski": round(kulc, 4),
                    "Conviction": round(conv, 2),
                    "Num_Antecedents": len(ante)
                })

    df_rules = pd.DataFrame(rules)
    if not df_rules.empty:
        df_rules = df_rules.sort_values(by=["Lift", "Confidence"], ascending=False)
    return df_rules


# ----------------------------------------------------------------------
# Main Execution Pipeline
# ----------------------------------------------------------------------
def execute_association_pipeline():
    print("=" * 70)
    print("PHASE 6: Association Rule Mining (Apriori vs FP-Growth Benchmark)")
    print("=" * 70)

    # 1. Load Job-Level table and construct shopping basket transactions
    jl = pd.read_csv(TABLES_DIR / "02_job_level_features.csv")
    print(f"Constructing transaction baskets for {len(jl):,} jobs...")

    transactions = []
    weights = jl["weight_job"].values.astype(float)

    for _, row in jl.iterrows():
        basket = set()
        basket.add(f"Tier={row['priority_tier']}")
        basket.add(f"SchedClass={int(row['scheduling_class'])}")
        basket.add(f"AutoScale={VERTICAL_SCALING_MAP.get(int(row['vertical_scaling']), 'Unknown')}")
        basket.add(f"Scheduler={SCHEDULER_MAP.get(int(row['scheduler']), 'Default')}")
        basket.add("Hierarchy=Child" if row["is_child_job"] == 1 else "Hierarchy=Root")
        basket.add("Limit=MachineLimit" if row["has_machine_limit"] == 1 else "Limit=NoLimit")
        basket.add(f"Fleet={row['task_count_bin']}")
        basket.add(f"CPUReq={row['cpu_req_bin']}")
        basket.add(f"MemReq={row['mem_req_bin']}")
        if row["has_task_eviction"] == 1:
            basket.add("Symptom=TaskEviction")
        if row["has_task_fail"] == 1:
            basket.add("Symptom=TaskFailure")
        basket.add(f"Outcome={row['outcome']}")

        transactions.append(basket)

    print(f"[+] Prepared {len(transactions):,} transactions. Example transaction:")
    print("   ", list(transactions[0]))

    # 2. Benchmark Apriori vs FP-Growth across multiple min_support thresholds
    print("\n--- Benchmarking FP-Growth vs Candidate-Generating Apriori ---")
    support_levels = [0.10, 0.05, 0.02, 0.01]
    benchmark_records = []

    for supp in support_levels:
        print(f"\nEvaluating min_support = {supp * 100:.1f}%...")

        # Benchmark FP-Growth
        t0 = time.time()
        fpg_itemsets = run_fpgrowth(transactions, min_support=supp, max_len=3)
        fpg_time = time.time() - t0

        # Benchmark Apriori
        t1 = time.time()
        ap_itemsets = run_apriori(transactions, min_support=supp, max_len=3)
        ap_time = time.time() - t1

        # Check equivalence
        identical = (set(fpg_itemsets.keys()) == set(ap_itemsets.keys()))
        speedup = ap_time / max(fpg_time, 1e-4)

        print(f"  * FP-Growth: {fpg_time:.3f}s ({len(fpg_itemsets):,} frequent itemsets)")
        print(f"  * Apriori:   {ap_time:.3f}s ({len(ap_itemsets):,} frequent itemsets)")
        print(f"  * Verification: Discovered identical itemsets = {identical} | Speedup: {speedup:.1f}x")

        benchmark_records.append({
            "min_support": supp,
            "min_support_pct": f"{supp * 100:.1f}%",
            "frequent_itemsets": len(fpg_itemsets),
            "apriori_time_s": round(ap_time, 3),
            "fpgrowth_time_s": round(fpg_time, 3),
            "fpgrowth_speedup": round(speedup, 1),
            "identical_itemsets": identical
        })

    bench_df = pd.DataFrame(benchmark_records)
    bench_df.to_csv(TABLES_DIR / "05_apriori_fpgrowth_benchmark.csv", index=False)
    print("\n[+] Saved Apriori vs FP-Growth benchmark to outputs/tables/05_apriori_fpgrowth_benchmark.csv")
    print(bench_df.to_string(index=False))

    # 3. Rule Mining at min_support = 0.005 with FP-Growth (all 25,746 jobs)
    print("\n--- Mining Diagnostic Rules with FP-Growth (Support >= 0.5%, Confidence >= 30%) ---")
    t_rule = time.time()
    fpg_itemsets_final = run_fpgrowth(transactions, min_support=0.005, max_len=4)
    print(f"Mined {len(fpg_itemsets_final):,} frequent itemsets in {time.time()-t_rule:.2f}s")
    unweighted_rules = extract_association_rules(fpg_itemsets_final, min_confidence=0.30, min_lift=1.2)
    unweighted_rules.to_csv(TABLES_DIR / "05_top_association_rules.csv", index=False)
    print(f"[+] Discovered {len(unweighted_rules):,} strong association rules.")

    # Filter rules with Outcome in Consequent
    diag_rules = unweighted_rules[unweighted_rules["Consequent"].str.contains("Outcome=")]
    print("\nTop 5 Failure & Kill Diagnostic Rules (Unweighted):")
    print(diag_rules.head(5)[["Antecedent", "Consequent", "Support", "Confidence", "Lift", "Kulczynski", "Conviction"]].to_string(index=False))

    # 4. Over-and-Above: Sample-Weighted Association Mining
    print("\n--- Over-and-Above Extension: Sample-Weighted Association Mining ---")
    weighted_itemsets = run_fpgrowth(transactions, min_support=0.005, weights=weights, max_len=4)
    weighted_rules = extract_association_rules(weighted_itemsets, min_confidence=0.30, min_lift=1.2)
    weighted_rules.to_csv(TABLES_DIR / "05_sample_weighted_rules.csv", index=False)
    print(f"[+] Discovered {len(weighted_rules):,} sample-weighted association rules (incorporating weight_job=200).")

    diag_weighted = weighted_rules[weighted_rules["Consequent"].str.contains("Outcome=")]
    print("\nTop 5 Diagnostic Rules under Sample-Weighted Mining:")
    print(diag_weighted.head(5)[["Antecedent", "Consequent", "Support", "Confidence", "Lift", "Kulczynski"]].to_string(index=False))

    # 5. Visualizations: Benchmark plot and Scatter of Rules
    # Figure A: Benchmark Runtime
    fig, ax = plt.subplots(figsize=(8, 5))
    x_pos = np.arange(len(bench_df))
    width = 0.35

    ax.bar(x_pos - width/2, bench_df["apriori_time_s"], width, label="Apriori (Candidate Generation)", color="#d62728")
    ax.bar(x_pos + width/2, bench_df["fpgrowth_time_s"], width, label="FP-Growth (2-Scan FP-Tree)", color="#2ca02c")

    ax.set_title("Runtime Benchmark: Apriori vs FP-Growth across Min Support")
    ax.set_xlabel("Minimum Support Threshold")
    ax.set_ylabel("Execution Time (Seconds, Log Scale)")
    ax.set_yscale("log")
    ax.set_xticks(x_pos)
    ax.set_xticklabels(bench_df["min_support_pct"])
    ax.legend()
    ax.grid(True, linestyle=":", alpha=0.6)

    plt.tight_layout()
    fig.savefig(FIGURES_DIR / "05_apriori_vs_fpgrowth_benchmark.png", dpi=300, bbox_inches="tight")
    plt.close()
    print("[+] Saved benchmark figure to outputs/figures/05_apriori_vs_fpgrowth_benchmark.png")

    # Figure B: Rules Scatter Plot (Support vs Confidence vs Lift)
    if not unweighted_rules.empty:
        fig, ax = plt.subplots(figsize=(9, 6))
        scatter = ax.scatter(
            unweighted_rules["Support"],
            unweighted_rules["Confidence"],
            c=unweighted_rules["Lift"],
            cmap="viridis",
            alpha=0.6,
            edgecolors="none"
        )
        cbar = plt.colorbar(scatter, ax=ax)
        cbar.set_label("Lift (> 1.2)")
        ax.set_title("Association Rules: Support vs Confidence (Color = Lift)")
        ax.set_xlabel("Support")
        ax.set_ylabel("Confidence")
        ax.grid(True, linestyle=":", alpha=0.5)

        plt.tight_layout()
        fig.savefig(FIGURES_DIR / "05_rules_support_confidence_lift.png", dpi=300, bbox_inches="tight")
        plt.close()
        print("[+] Saved rules scatter plot to outputs/figures/05_rules_support_confidence_lift.png")

    print("\n[✓] Phase 6 completed successfully.")

if __name__ == "__main__":
    execute_association_pipeline()

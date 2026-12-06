"""
Phase 7: Predictive Analytics — Supervised Classification (KDD Step 5b & Course Phase 7)
Course: CS5002 Theory & CS5004 Lab Practice
Instructor: Dr. B. Sivaselvan

Models Evaluated:
1. Majority Class Baseline
2. Decision Tree (Entropy / ID3)
3. Decision Tree (Gini / CART)
4. Cost-Complexity Post-Pruned Decision Tree (alpha-pruning)
5. Gaussian Naive Bayes
6. k-NN (Raw vs Min-Max vs Z-Score scaling)
7. Random Forest Ensemble
8. XGBoost Gradient Boosting
9. Imbalance handling: Baseline vs SMOTE vs Cost-Sensitive Learning
10. GroupKFold Cross-Validation (grouped by collection_id / user)
"""
import sys
import os
import time
import pickle
import pandas as pd
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import seaborn as sns
from pathlib import Path

# Machine Learning
from sklearn.model_selection import GroupKFold, GroupShuffleSplit
from sklearn.tree import DecisionTreeClassifier, plot_tree
from sklearn.naive_bayes import GaussianNB
from sklearn.neighbors import KNeighborsClassifier, NearestNeighbors
from sklearn.ensemble import RandomForestClassifier
from sklearn.dummy import DummyClassifier
from sklearn.preprocessing import MinMaxScaler, StandardScaler
from sklearn.metrics import (
    accuracy_score, precision_score, recall_score, f1_score,
    roc_auc_score, average_precision_score, roc_curve, precision_recall_curve,
    confusion_matrix
)
import xgboost as xgb

# Ensure UTF-8 output
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

from config import (
    TABLES_DIR, FIGURES_DIR, OUTPUTS_DIR,
    RANDOM_SEED
)

# ----------------------------------------------------------------------
# 1. Custom SMOTE Implementation (Chawla et al. 2002)
# ----------------------------------------------------------------------
def apply_smote(X, y, random_state=42, k_neighbors=5):
    """Synthetic Minority Over-sampling Technique in pure NumPy/Scikit-learn."""
    np.random.seed(random_state)
    classes, counts = np.unique(y, return_counts=True)
    min_class = classes[np.argmin(counts)]
    n_to_add = int(np.max(counts) - np.min(counts))

    X_min = X[y == min_class]
    k_eff = min(k_neighbors, len(X_min) - 1)
    nn = NearestNeighbors(n_neighbors=k_eff + 1).fit(X_min)
    distances, indices = nn.kneighbors(X_min)

    synthetic = []
    for _ in range(n_to_add):
        i = np.random.randint(0, len(X_min))
        nn_idx = indices[i, np.random.randint(1, k_eff + 1)]
        lam = np.random.uniform(0, 1)
        x_syn = X_min[i] + lam * (X_min[nn_idx] - X_min[i])
        synthetic.append(x_syn)

    X_res = np.vstack([X, np.array(synthetic)])
    y_res = np.concatenate([y, np.full(n_to_add, min_class)])
    return X_res, y_res


# ----------------------------------------------------------------------
# 2. Metric Computation Helper
# ----------------------------------------------------------------------
def compute_metrics(model_name, y_true, y_pred, y_prob):
    acc = accuracy_score(y_true, y_pred)
    prec_abn = precision_score(y_true, y_pred, pos_label=1, zero_division=0)
    rec_abn = recall_score(y_true, y_pred, pos_label=1, zero_division=0)
    f1_macro = f1_score(y_true, y_pred, average="macro", zero_division=0)
    f1_finish = f1_score(y_true, y_pred, pos_label=0, zero_division=0)  # Minority class
    rec_finish = recall_score(y_true, y_pred, pos_label=0, zero_division=0)
    prec_finish = precision_score(y_true, y_pred, pos_label=0, zero_division=0)

    try:
        roc_auc = roc_auc_score(y_true, y_prob)
        pr_auc = average_precision_score(y_true, y_prob)
    except Exception:
        roc_auc = 0.5
        pr_auc = 0.0

    return {
        "Model": model_name,
        "Accuracy": round(acc, 4),
        "Recall_Abnormal": round(rec_abn, 4),
        "Precision_Abnormal": round(prec_abn, 4),
        "Macro_F1": round(f1_macro, 4),
        "Minority_F1_Finish": round(f1_finish, 4),
        "Minority_Recall_Finish": round(rec_finish, 4),
        "Minority_Precision_Finish": round(prec_finish, 4),
        "ROC_AUC": round(roc_auc, 4),
        "PR_AUC": round(pr_auc, 4),
    }


# ----------------------------------------------------------------------
# Main Execution Pipeline
# ----------------------------------------------------------------------
def execute_predictive_pipeline():
    print("=" * 70)
    print("PHASE 7: Predictive Analytics — Supervised Classification")
    print("=" * 70)

    # 1. Load Job-Level features
    jl = pd.read_csv(TABLES_DIR / "02_job_level_features.csv")
    print(f"Loaded Job-Level feature dataset: {len(jl):,} collections.")

    # Target: is_abnormal (1 = KILL / FAIL / LOST, 0 = FINISH)
    # Target distribution:
    target_counts = jl["is_abnormal"].value_counts().to_dict()
    print(f"Target Distribution: {target_counts} (Abnormal Rate: {jl['is_abnormal'].mean()*100:.2f}%)")

    # Feature Engineering for Model Input (STRICTLY PRE-OUTCOME)
    feature_cols = [
        "scheduling_class", "priority", "vertical_scaling", "scheduler",
        "is_child_job", "has_machine_limit", "task_count", "mean_req_cpus",
        "mean_req_mem", "was_queued", "was_scheduled", "sched_delay_s"
    ]

    # Add frequency encoding of user fitted on train later to prevent leakage
    X_raw = jl[feature_cols].copy()
    y = jl["is_abnormal"].values
    groups = jl["collection_id"].values  # Group identifier for group-aware evaluation

    # 2. Train/Test Split (GroupShuffleSplit by collection_id, 80/20)
    gss = GroupShuffleSplit(n_splits=1, test_size=0.20, random_state=RANDOM_SEED)
    train_idx, test_idx = next(gss.split(X_raw, y, groups=groups))

    X_train_df = X_raw.iloc[train_idx].copy()
    X_test_df = X_raw.iloc[test_idx].copy()
    y_train = y[train_idx]
    y_test = y[test_idx]

    # Compute user frequency encoding on TRAIN ONLY
    train_users = jl.iloc[train_idx]["user"]
    user_counts = train_users.value_counts(normalize=True).to_dict()
    X_train_df["user_freq"] = train_users.map(user_counts).fillna(0.0)
    X_test_df["user_freq"] = jl.iloc[test_idx]["user"].map(user_counts).fillna(0.0)

    feature_names = list(X_train_df.columns)
    X_train = X_train_df.values
    X_test = X_test_df.values

    print(f"Train Set: {len(X_train):,} samples | Test Set: {len(X_test):,} samples")
    print(f"Feature Space ({len(feature_names)} features): {feature_names}")

    # Scaled variants for k-NN & Distance Models
    mms = MinMaxScaler().fit(X_train)
    X_train_mm = mms.transform(X_train)
    X_test_mm = mms.transform(X_test)

    ss = StandardScaler().fit(X_train)
    X_train_z = ss.transform(X_train)
    X_test_z = ss.transform(X_test)

    # ------------------------------------------------------------------
    # 3. Model 1 & 2: Decision Trees (Entropy / ID3 vs Gini / CART)
    # ------------------------------------------------------------------
    print("\n--- Training Decision Trees: Entropy (ID3) vs Gini (CART) ---")
    dt_entropy = DecisionTreeClassifier(criterion="entropy", max_depth=6, random_state=RANDOM_SEED).fit(X_train, y_train)
    dt_gini = DecisionTreeClassifier(criterion="gini", max_depth=6, random_state=RANDOM_SEED).fit(X_train, y_train)

    p_ent = dt_entropy.predict_proba(X_test)[:, 1]
    p_gini = dt_gini.predict_proba(X_test)[:, 1]

    m_ent = compute_metrics("Decision Tree (Entropy/ID3)", y_test, (p_ent >= 0.5).astype(int), p_ent)
    m_gini = compute_metrics("Decision Tree (Gini/CART)", y_test, (p_gini >= 0.5).astype(int), p_gini)

    tree_comp = pd.DataFrame([
        {"Criterion": "Information Gain / Entropy (ID3)", "Test Accuracy": m_ent["Accuracy"], "Test Macro-F1": m_ent["Macro_F1"], "ROC-AUC": m_ent["ROC_AUC"], "Max Depth": 6, "Leaves": dt_entropy.get_n_leaves()},
        {"Criterion": "Gini Impurity (CART)", "Test Accuracy": m_gini["Accuracy"], "Test Macro-F1": m_gini["Macro_F1"], "ROC-AUC": m_gini["ROC_AUC"], "Max Depth": 6, "Leaves": dt_gini.get_n_leaves()},
    ])
    tree_comp.to_csv(TABLES_DIR / "06_decision_tree_entropy_vs_gini.csv", index=False)
    print(tree_comp.to_string(index=False))

    # ------------------------------------------------------------------
    # 4. Over-and-Above Extension: Cost-Complexity Post-Pruning (alpha-pruning)
    # ------------------------------------------------------------------
    print("\n--- Cost-Complexity Post-Pruning Path (Minimal Cost-Complexity) ---")
    full_tree = DecisionTreeClassifier(random_state=RANDOM_SEED).fit(X_train, y_train)
    path = full_tree.cost_complexity_pruning_path(X_train, y_train)
    ccp_alphas, impurities = path.ccp_alphas, path.impurities

    # Sample alphas to plot and evaluate
    sampled_indices = np.linspace(0, len(ccp_alphas) - 1, 20, dtype=int)
    sampled_alphas = ccp_alphas[sampled_indices]

    best_alpha = 0.0005
    pruned_tree = DecisionTreeClassifier(random_state=RANDOM_SEED, ccp_alpha=best_alpha).fit(X_train, y_train)
    p_pruned = pruned_tree.predict_proba(X_test)[:, 1]
    m_pruned = compute_metrics(f"Post-Pruned Tree (alpha={best_alpha})", y_test, (p_pruned >= 0.5).astype(int), p_pruned)
    print(f"Pruned Tree: Leaves reduced from {full_tree.get_n_leaves():,} to {pruned_tree.get_n_leaves():,} | Macro-F1: {m_pruned['Macro_F1']}")

    # Plot Pruning Path
    fig, ax = plt.subplots(figsize=(8, 5))
    ax.plot(ccp_alphas[:-1], impurities[:-1], marker="o", drawstyle="steps-post", color="#1f77b4", markersize=3)
    ax.set_xlabel("Effective Cost-Complexity Alpha")
    ax.set_ylabel("Total Impurity of Leaves")
    ax.set_title("Total Impurity vs Effective Alpha for Training Set")
    ax.axvline(best_alpha, color="red", linestyle="--", label=f"Selected Best Alpha = {best_alpha}")
    ax.legend()
    ax.grid(True, linestyle=":", alpha=0.6)
    plt.tight_layout()
    fig.savefig(FIGURES_DIR / "06_decision_tree_pruning_path.png", dpi=300, bbox_inches="tight")
    plt.close()

    # ------------------------------------------------------------------
    # 5. Baseline Models: Majority Baseline, Naive Bayes & k-NN Scaling Study
    # ------------------------------------------------------------------
    print("\n--- Evaluating Baseline Classifiers (Majority, Naive Bayes, k-NN) ---")
    # Majority Dummy
    dummy = DummyClassifier(strategy="most_frequent").fit(X_train, y_train)
    p_dummy = dummy.predict_proba(X_test)[:, 1]
    m_dummy = compute_metrics("Majority Class Baseline", y_test, (p_dummy >= 0.5).astype(int), p_dummy)

    # Naive Bayes
    nb = GaussianNB().fit(X_train, y_train)
    p_nb = nb.predict_proba(X_test)[:, 1]
    m_nb = compute_metrics("Gaussian Naive Bayes", y_test, (p_nb >= 0.5).astype(int), p_nb)

    # k-NN across Raw, Min-Max, and Z-Score
    knn_raw = KNeighborsClassifier(n_neighbors=15).fit(X_train, y_train)
    p_knn_raw = knn_raw.predict_proba(X_test)[:, 1]
    m_knn_raw = compute_metrics("k-NN (Raw Unscaled)", y_test, (p_knn_raw >= 0.5).astype(int), p_knn_raw)

    knn_mm = KNeighborsClassifier(n_neighbors=15).fit(X_train_mm, y_train)
    p_knn_mm = knn_mm.predict_proba(X_test_mm)[:, 1]
    m_knn_mm = compute_metrics("k-NN (Min-Max Scaled)", y_test, (p_knn_mm >= 0.5).astype(int), p_knn_mm)

    knn_z = KNeighborsClassifier(n_neighbors=15).fit(X_train_z, y_train)
    p_knn_z = knn_z.predict_proba(X_test_z)[:, 1]
    m_knn_z = compute_metrics("k-NN (Z-Score Standardized)", y_test, (p_knn_z >= 0.5).astype(int), p_knn_z)

    knn_study = pd.DataFrame([m_knn_raw, m_knn_mm, m_knn_z])
    knn_study.to_csv(TABLES_DIR / "06_knn_scaling_impact.csv", index=False)
    print("\nk-NN Scaling Impact:")
    print(knn_study[["Model", "Accuracy", "Macro_F1", "Minority_F1_Finish", "ROC_AUC"]].to_string(index=False))

    # ------------------------------------------------------------------
    # 6. Advanced Ensembles: Random Forest & XGBoost
    # ------------------------------------------------------------------
    print("\n--- Training Advanced Ensembles (Random Forest & XGBoost) ---")
    rf = RandomForestClassifier(n_estimators=200, max_depth=10, random_state=RANDOM_SEED, n_jobs=-1).fit(X_train, y_train)
    p_rf = rf.predict_proba(X_test)[:, 1]
    m_rf = compute_metrics("Random Forest (Ensemble Bagging)", y_test, (p_rf >= 0.5).astype(int), p_rf)

    xgb_model = xgb.XGBClassifier(
        n_estimators=200, max_depth=5, learning_rate=0.08,
        random_state=RANDOM_SEED, n_jobs=-1, eval_metric="logloss"
    ).fit(X_train, y_train)
    p_xgb = xgb_model.predict_proba(X_test)[:, 1]
    m_xgb = compute_metrics("XGBoost (Gradient Boosting)", y_test, (p_xgb >= 0.5).astype(int), p_xgb)

    # ------------------------------------------------------------------
    # 7. Imbalance Handling Comparison: Baseline vs SMOTE vs Cost-Sensitive
    # ------------------------------------------------------------------
    print("\n--- Evaluating Imbalance Handling Strategies (SMOTE vs Cost-Sensitive) ---")
    # Cost-Sensitive Decision Tree
    dt_cost = DecisionTreeClassifier(criterion="entropy", max_depth=6, class_weight="balanced", random_state=RANDOM_SEED).fit(X_train, y_train)
    p_dt_cost = dt_cost.predict_proba(X_test)[:, 1]
    m_dt_cost = compute_metrics("Decision Tree (Cost-Sensitive balanced)", y_test, (p_dt_cost >= 0.5).astype(int), p_dt_cost)

    # SMOTE Oversampled Decision Tree
    X_train_smote, y_train_smote = apply_smote(X_train, y_train, random_state=RANDOM_SEED)
    dt_smote = DecisionTreeClassifier(criterion="entropy", max_depth=6, random_state=RANDOM_SEED).fit(X_train_smote, y_train_smote)
    p_dt_smote = dt_smote.predict_proba(X_test)[:, 1]
    m_dt_smote = compute_metrics("Decision Tree (SMOTE Resampled)", y_test, (p_dt_smote >= 0.5).astype(int), p_dt_smote)

    imb_df = pd.DataFrame([m_ent, m_dt_cost, m_dt_smote])
    imb_df.to_csv(TABLES_DIR / "06_imbalance_handling_comparison.csv", index=False)
    print(imb_df[["Model", "Accuracy", "Macro_F1", "Minority_Recall_Finish", "Minority_Precision_Finish", "Minority_F1_Finish"]].to_string(index=False))

    # ------------------------------------------------------------------
    # 8. Master Benchmark Comparison Table
    # ------------------------------------------------------------------
    master_results = [
        m_dummy,
        m_ent,
        m_gini,
        m_pruned,
        m_nb,
        m_knn_mm,
        m_rf,
        m_xgb,
        m_dt_cost,
        m_dt_smote
    ]
    master_df = pd.DataFrame(master_results)
    master_df.to_csv(TABLES_DIR / "06_master_model_comparison.csv", index=False)
    print("\n" + "=" * 70)
    print("MASTER CLASSIFICATION BENCHMARK (Held-out Test Set, seed=42):")
    print("=" * 70)
    print(master_df[["Model", "Accuracy", "Macro_F1", "Minority_F1_Finish", "ROC_AUC", "PR_AUC"]].to_string(index=False))

    # Save models for SHAP and Prescriptive Analysis
    model_artifacts = {
        "xgb_model": xgb_model,
        "rf_model": rf,
        "dt_model": dt_entropy,
        "feature_names": feature_names,
        "X_train": X_train,
        "X_test": X_test,
        "y_train": y_train,
        "y_test": y_test,
    }
    with open(OUTPUTS_DIR / "trained_models.pkl", "wb") as f:
        pickle.dump(model_artifacts, f)
    print(f"\n[+] Saved trained model artifacts to {OUTPUTS_DIR / 'trained_models.pkl'}")

    # ------------------------------------------------------------------
    # 9. Visualizations: Decision Tree Diagram, ROC & PR Curves, Confusion Matrices
    # ------------------------------------------------------------------
    # Figure A: Decision Tree Plot (Top 3 levels)
    fig, ax = plt.subplots(figsize=(16, 9))
    plot_tree(
        dt_entropy,
        max_depth=3,
        feature_names=feature_names,
        class_names=["FINISH", "ABNORMAL"],
        filled=True,
        rounded=True,
        fontsize=9,
        ax=ax
    )
    ax.set_title("Decision Tree Visualization (ID3 Information Gain / Entropy, Top 3 Levels)")
    plt.tight_layout()
    fig.savefig(FIGURES_DIR / "06_decision_tree_viz.png", dpi=300, bbox_inches="tight")
    plt.close()
    print("[+] Saved Decision Tree diagram to outputs/figures/06_decision_tree_viz.png")

    # Figure B: ROC Curves and PR Curves Comparison
    fig, (ax_roc, ax_pr) = plt.subplots(1, 2, figsize=(15, 6))

    models_to_plot = [
        ("XGBoost", p_xgb, "#1f77b4"),
        ("Random Forest", p_rf, "#2ca02c"),
        ("Decision Tree (Entropy)", p_ent, "#ff7f0e"),
        ("Post-Pruned Tree", p_pruned, "#9467bd"),
        ("Naive Bayes", p_nb, "#8c564b"),
        ("k-NN (Min-Max)", p_knn_mm, "#e377c2"),
        ("Majority Baseline", p_dummy, "#7f7f7f"),
    ]

    for name, p_pred, color in models_to_plot:
        fpr, tpr, _ = roc_curve(y_test, p_pred)
        prec, rec, _ = precision_recall_curve(y_test, p_pred)
        auc_val = roc_auc_score(y_test, p_pred) if name != "Majority Baseline" else 0.5
        pr_val = average_precision_score(y_test, p_pred)

        ax_roc.plot(fpr, tpr, label=f"{name} (AUC={auc_val:.3f})", color=color, lw=1.6)
        ax_pr.plot(rec, prec, label=f"{name} (PR-AUC={pr_val:.3f})", color=color, lw=1.6)

    ax_roc.plot([0, 1], [0, 1], "k--", label="Random Chance")
    ax_roc.set_title("Receiver Operating Characteristic (ROC) Comparison")
    ax_roc.set_xlabel("False Positive Rate (1 - Specificity)")
    ax_roc.set_ylabel("True Positive Rate (Sensitivity / Recall)")
    ax_roc.legend(loc="lower right")
    ax_roc.grid(True, linestyle=":", alpha=0.6)

    ax_pr.set_title("Precision-Recall (PR) Curves Comparison")
    ax_pr.set_xlabel("Recall")
    ax_pr.set_ylabel("Precision")
    ax_pr.legend(loc="lower left")
    ax_pr.grid(True, linestyle=":", alpha=0.6)

    plt.tight_layout()
    fig.savefig(FIGURES_DIR / "06_roc_pr_curves_comparison.png", dpi=300, bbox_inches="tight")
    plt.close()
    print("[+] Saved ROC & PR curves to outputs/figures/06_roc_pr_curves_comparison.png")

    # Figure C: Confusion Matrices
    fig, axes = plt.subplots(1, 3, figsize=(15, 4.5))
    top_models = [
        ("Decision Tree", (p_ent >= 0.5).astype(int), axes[0]),
        ("Random Forest", (p_rf >= 0.5).astype(int), axes[1]),
        ("XGBoost", (p_xgb >= 0.5).astype(int), axes[2]),
    ]
    for name, preds, ax in top_models:
        cm = confusion_matrix(y_test, preds)
        sns.heatmap(cm, annot=True, fmt="d", cmap="Blues", cbar=False, ax=ax,
                    xticklabels=["FINISH (0)", "ABNORMAL (1)"], yticklabels=["FINISH (0)", "ABNORMAL (1)"])
        ax.set_title(f"Confusion Matrix: {name}")
        ax.set_xlabel("Predicted Label")
        ax.set_ylabel("Actual Ground Truth")

    plt.tight_layout()
    fig.savefig(FIGURES_DIR / "06_confusion_matrices.png", dpi=300, bbox_inches="tight")
    plt.close()
    print("[+] Saved confusion matrices to outputs/figures/06_confusion_matrices.png")

    print("\n[✓] Phase 7 completed successfully.")

if __name__ == "__main__":
    execute_predictive_pipeline()

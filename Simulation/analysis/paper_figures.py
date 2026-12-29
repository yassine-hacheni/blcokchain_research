"""Figures of the paper, drawn only from the raw results/<experiment>/runs.csv files.

    python analysis/paper_figures.py            # all figures whose data exist
"""
from __future__ import annotations

import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.patches import FancyBboxPatch  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
RES, FIG = ROOT / "results", ROOT / "results" / "figures"
BLUE, ORANGE, AQUA = "#257de0", "#f47230", "#00b894"
INK, MUTED, GRID = "#191919", "#666666", "#e3e3e3"
ORD = {1: "#84b9f3", 10: "#338ced", 50: "#1b64be", 100: "#0e3d7e"}  # ordinal ramp for B
COL = {"reputation": BLUE, "periodic": ORANGE, "manual": AQUA}
NAME = {"reputation": "Reputation", "periodic": "Periodic (60 s)", "manual": "Manual"}
PROFILES = ["fast", "normal", "slow", "congested"]
W1 = 3.45  # one IEEE column, inches

plt.rcParams.update({
    "font.family": "serif", "font.serif": ["Times New Roman", "DejaVu Serif"], "font.size": 8,
    "axes.titlesize": 8, "axes.labelsize": 8, "xtick.labelsize": 7.5, "ytick.labelsize": 7.5,
    "legend.fontsize": 7.5, "axes.spines.top": False, "axes.spines.right": False,
    "axes.edgecolor": MUTED, "axes.linewidth": 0.6, "text.color": INK, "axes.labelcolor": INK,
    "xtick.color": INK, "ytick.color": INK, "axes.grid": True, "grid.color": GRID,
    "grid.linewidth": 0.5, "axes.axisbelow": True, "legend.frameon": False, "lines.linewidth": 1.5,
})


def load(name):
    p = RES / name / "runs.csv"
    return pd.read_csv(p) if p.exists() else None


def save(fig, name):
    FIG.mkdir(parents=True, exist_ok=True)
    fig.savefig(FIG / f"{name}.png", dpi=300, bbox_inches="tight", pad_inches=0.04)
    plt.close(fig)
    print("figure", name)


def bars(ax, labels, vals, color, fmt=None, width=0.6, err=None):
    x = np.arange(len(labels))
    ax.bar(x, vals, width=width, color=color, yerr=err, error_kw={"lw": 0.8, "capsize": 2, "ecolor": MUTED})
    ax.set_xticks(x, labels)
    ax.grid(axis="x", visible=False)
    if fmt:
        for xi, v in zip(x, vals):
            ax.annotate(fmt.format(v), (xi, v), xytext=(0, 2), textcoords="offset points",
                        ha="center", va="bottom", fontsize=7)
        ax.margins(y=0.15)


def box(ax, groups, labels, colors):
    bp = ax.boxplot(groups, tick_labels=labels, widths=0.5, patch_artist=True,
                    medianprops={"color": INK, "lw": 1.2}, whiskerprops={"color": MUTED, "lw": 0.8},
                    capprops={"color": MUTED, "lw": 0.8},
                    flierprops={"marker": "o", "ms": 3, "mec": MUTED, "mfc": "none"})
    for b, c in zip(bp["boxes"], colors):
        b.set(facecolor=c, edgecolor=MUTED, lw=0.6)
    ax.grid(axis="x", visible=False)


# ---------------------------------------------------------------------- S1
def fig_s1():
    d = load("s1")
    if d is None:
        return
    m = d[(d.baseline == 0) & d.interval_s.isin([1, 5])]  # T = 15, 30 s equal T = 5 s exactly
    styles = {1.0: (ORANGE, "s", "T = 1 s"), 5.0: (BLUE, "o", "T = 5, 15 or 30 s (identical)")}
    for col, ylab, name in (("throughput_rec_s", "Accepted throughput (rec/s)", "s1_throughput"),
                            ("detection_delay_s", "Median detection delay (s)", "s1_detection_delay"),
                            ("anchor_latency_p95_s", "Commit latency, p95 (s)", "s1_anchor_latency")):
        fig, ax = plt.subplots(figsize=(W1, 2.1))
        for t, (c, mk, lab) in styles.items():
            g = m[m.interval_s == t].groupby("batch_size")[col].median()
            ax.plot(g.index, g.values, color=c, marker=mk, ms=5, label=lab, mec="white", mew=0.7)
        ax.set(xlabel="Batch size B (records)", ylabel=ylab)
        ax.set_xticks([1, 10, 50, 100])
        ax.set_ylim(0, {"throughput_rec_s": 60, "detection_delay_s": 2.4, "anchor_latency_p95_s": 2.2}[col])
        ax.legend(loc="lower right")
        save(fig, name)
    a = m.groupby(["batch_size", "interval_s"])[["detection_delay_s", "ledger_bytes_per_record"]].median().reset_index()
    a = a[(a.interval_s == 5) | (a.batch_size >= 50)]
    fig, ax = plt.subplots(figsize=(W1, 2.3))
    ax.scatter(a.detection_delay_s, a.ledger_bytes_per_record, s=26, color=BLUE, edgecolor="white", lw=0.7, zorder=3)
    off = {(1, 5): (6, -2, "left"), (10, 5): (6, 2, "left"), (50, 1): (3, 6, "left"),
           (50, 5): (6, 2, "left"), (100, 1): (-3, -10, "right"), (100, 5): (-6, 4, "right")}
    for r in a.itertuples():
        dx, dy, ha = off[(int(r.batch_size), int(r.interval_s))]
        lab = f"B={r.batch_size:g}" + ("" if r.batch_size < 50 else (", T=1" if r.interval_s == 1 else ", T≥5"))
        ax.annotate(lab, (r.detection_delay_s, r.ledger_bytes_per_record), xytext=(dx, dy),
                    textcoords="offset points", ha=ha, fontsize=7)
    ax.set_yscale("log")
    ax.set(xlabel="Median detection delay (s)", ylabel="Anchor payload per record\n(bytes, log scale)")
    ax.set_xlim(0.6, 2.25)
    save(fig, "s1_pareto")


def fig_s1_variants():
    d = load("s1_audit")
    if d is not None:
        order = ["verify_after_commit", "hybrid", "periodic_full", "random_sampling", "on_demand"]
        lab = ["At commit", "Hybrid", "Periodic full", "Sampling 10%", "On demand"]
        g = d.groupby("audit_strategy")
        fig, ax = plt.subplots(1, 2, figsize=(W1, 1.9), sharey=True)
        y = np.arange(5)[::-1]
        for a, vals, fmt, xl in ((ax[0], g.detection_delay_s.median()[order], "{:.1f}", "Median delay (s)"),
                                 (ax[1], g.audit_cpu_ms.mean()[order] / 1000, "{:.1f}", "Audit CPU (s per run)")):
            a.barh(y, vals, height=0.55, color=BLUE)
            for yi, v in zip(y, vals):
                a.annotate(fmt.format(v), (v, yi), xytext=(2, 0), textcoords="offset points", va="center", fontsize=7)
            a.set_xlabel(xl)
            a.margins(x=0.28)
            a.grid(axis="y", visible=False)
        ax[0].set_yticks(y, lab)
        fig.tight_layout(w_pad=0.8)
        save(fig, "s1_audit_strategies")
    d = load("s1_tamper")
    if d is not None:
        order = ["pre_anchoring", "selective", "historical", "multiple", "repeated"]
        fig, ax = plt.subplots(figsize=(W1, 2.1))
        box(ax, [d[d.tamper_scenario == k].detection_delay_s.dropna() for k in order],
            ["Pre-\nanchoring", "Selective", "Historical", "Multiple", "Repeated"], [BLUE] * 5)
        ax.set_ylabel("Detection delay (s)")
        ax.set_ylim(0)
        save(fig, "s1_tamper_scenarios")
    d = load("s1_queue")
    if d is not None:
        g = d.groupby("lambda_global")
        x = [str(int(v)) for v in g.groups]
        fig, ax = plt.subplots(1, 2, figsize=(W1, 1.9))
        bars(ax[0], x, g.throughput_rec_s.mean().values, BLUE, "{:.0f}")
        ax[0].axhline(150, color=MUTED, lw=0.8)
        ax[0].annotate("service rate", (0.02, 150), xycoords=("axes fraction", "data"), xytext=(0, 2),
                       textcoords="offset points", fontsize=7, color=MUTED)
        ax[0].set(xlabel="Nominal load (rec/s)", ylabel="Accepted (rec/s)")
        bars(ax[1], x, g.drop_rate.mean().values * 100, BLUE, "{:.0f}%")
        ax[1].set(xlabel="Nominal load (rec/s)", ylabel="Dropped (%)")
        fig.tight_layout(w_pad=0.8)
        save(fig, "s1_queue_loads")


# ---------------------------------------------------------------------- S2
def fig_s2():
    d = load("s2")
    if d is None:
        return
    d = d[(d.strategy != "manual") | (d.manual_profile == "normal")]
    subs = [("s2b", "5%\n(S2-b)"), ("s2d", "15%\n(S2-d)"), ("s2a", "30%\n(S2-a)")]
    fig, ax = plt.subplots(1, 2, figsize=(W1, 2.2))
    for k, s in enumerate(("reputation", "periodic", "manual")):
        q = d[d.strategy == s]
        x = np.arange(3) + (k - 1) * 0.27
        med = [q[q.subscenario == c].damage_window_s for c, _ in subs]
        ax[0].bar(x, [m.mean() for m in med], width=0.24, color=COL[s], label=NAME[s])
        ax[1].bar(x, [100 * q[q.subscenario == c].detected.mean() for c, _ in subs], width=0.24, color=COL[s])
    for a, yl in zip(ax, ("Mean damage window W (s)", "Attacks detected (%)")):
        a.set_xticks(range(3), [n for _, n in subs])
        a.set_ylabel(yl)
        a.grid(axis="x", visible=False)
    fig.supxlabel("Violation rate of the compromised device", fontsize=8, y=0.03)
    fig.legend(*ax[0].get_legend_handles_labels(), ncol=3, loc="upper center", bbox_to_anchor=(0.5, 1.03),
               columnspacing=1, handlelength=1)
    fig.tight_layout(rect=(0, 0, 1, 0.95), w_pad=0.8)
    save(fig, "s2_damage_window")


def fig_s2_reputation():
    d = load("s2_reputation")
    if d is None or "n_revoked_before_compromise" not in d:
        print("skip s2_reputation: corrected runs not available")
        return
    rows = [("EWMA, τ = 0.6", "ewma", "fixed", 0.6), ("EWMA, τ = 0.7", "ewma", "fixed", 0.7),
            ("EWMA, adaptive", "ewma", "adaptive", None), ("Window, τ = 0.6", "sliding_window", "fixed", 0.6),
            ("Window, τ = 0.7", "sliding_window", "fixed", 0.7), ("Window, adaptive", "sliding_window", "adaptive", None),
            ("Periodic (60 s)", "periodic", "fixed", None), ("Manual", "manual", "fixed", None)]
    out = []
    for lab, me, mode, tau in rows:
        q = d[(d.method == me) & (d.tau_mode == mode)]
        if tau is not None:
            q = q[np.isclose(q.tau, tau)]
        a, c = q[q.subscenario == "s2a"], q[q.subscenario == "s2c"]
        out.append((lab, a.damage_window_s.median(), 100 * a.detected.mean(), 100 * c.fp_rate.mean()))
    y = np.arange(len(out))[::-1]
    fig, ax = plt.subplots(1, 2, figsize=(W1, 2.2), sharey=True)
    for a, i, xl in zip(ax, (1, 3), ("Median damage\nwindow (s), S2-a", "Benign devices\nrevoked (%), S2-c")):
        v = [r[i] for r in out]
        a.barh(y, v, height=0.55, color=[COL["periodic"] if r[0].startswith("Per") else COL["manual"]
                                         if r[0] == "Manual" else BLUE for r in out])
        for yi, x in zip(y, v):
            a.annotate(f"{x:.1f}", (x, yi), xytext=(2, 0),
                       textcoords="offset points", va="center", fontsize=7)
        a.set_xlabel(xl)
        a.margins(x=0.3)
        a.grid(axis="y", visible=False)
    ax[0].set_yticks(y, [r[0] for r in out])
    fig.tight_layout(w_pad=1)
    save(fig, "s2_reputation")


def fig_s2_profiles():
    d = load("s2_profiles")
    if d is None:
        return
    order = [("multi_2pct", "2% of\nfleet"), ("multi_5pct", "5% of\nfleet"), ("multi_10pct", "10% of\nfleet"),
             ("intermittent", "Inter-\nmittent"), ("gradual", "Gradual"), ("coordinated", "Coordi-\nnated"),
             ("low_intensity", "Low in-\ntensity")]
    fig, ax = plt.subplots(2, 1, figsize=(W1, 3.9))
    for k, s in enumerate(("reputation", "periodic", "manual")):
        q = d[d.strategy == s].groupby("subscenario")
        x = np.arange(len(order)) + (k - 1) * 0.27
        keys = [o for o, _ in order]
        ax[0].bar(x, q.damage_window_s.median()[keys], width=0.24, color=COL[s], label=NAME[s])
        ax[1].bar(x, 100 * q.compromised_revocation_rate.mean()[keys], width=0.24, color=COL[s])
    for a, yl in zip(ax, ("Median damage window W (s)", "Compromised devices\nrevoked (%)")):
        a.set_xticks(range(len(order)), [n for _, n in order], fontsize=6.8)
        a.set_ylabel(yl)
        a.grid(axis="x", visible=False)
    fig.legend(*ax[0].get_legend_handles_labels(), ncol=3, loc="upper center", bbox_to_anchor=(0.5, 1.02), columnspacing=1, handlelength=1)
    fig.tight_layout(rect=(0, 0, 1, 0.97), h_pad=0.8)
    save(fig, "s2_profiles")


def fig_s2_threshold():
    d = load("s2_threshold")
    if d is None:
        print("skip s2_roc: threshold sweep not available")
        return
    r = d[d.strategy == "reputation"].groupby("tau")
    p, m = d[d.strategy == "periodic"], d[d.strategy == "manual"]
    fig, ax = plt.subplots(1, 2, figsize=(W1, 2.2))
    for a, col, k, yl in ((ax[0], "damage_window_s", 1, "Mean damage window W (s)"),
                          (ax[1], "fp_rate", 100, "Benign devices revoked (%)")):
        v = r[col].mean() * k
        a.plot(v.index, v.values, color=BLUE, marker="o", ms=4.5, mec="white", mew=0.6, label="Reputation")
        a.axhline(p[col].mean() * k, color=ORANGE, lw=1.3, label=NAME["periodic"])
        a.axhline(m[col].mean() * k, color=AQUA, lw=1.3, label=NAME["manual"])
        a.set(xlabel="Threshold τ", ylabel=yl)
        a.set_ylim(0)
        a.set_xticks([0.3, 0.5, 0.7, 0.9])
    fig.legend(*ax[0].get_legend_handles_labels(), ncol=3, loc="upper center", bbox_to_anchor=(0.5, 1.03),
               columnspacing=1, handlelength=1.2)
    fig.tight_layout(rect=(0, 0, 1, 0.95), w_pad=0.8)
    save(fig, "s2_roc")


# ---------------------------------------------------------------------- S3 and sensitivity
def fig_s3():
    d = load("s3")
    if d is None:
        return
    pol = ["anchor_all", "reject_pending", "anchor_mark_revoked"]
    g = d.groupby("policy")
    fig, ax = plt.subplots(1, 2, figsize=(W1, 2.3), gridspec_kw={"width_ratios": [1.7, 1]})
    bot = np.zeros(3)
    for col, lab, c in (("pending_anchored", "Anchored", BLUE), ("pending_rejected", "Rejected", ORANGE),
                        ("pending_marked", "Anchored and marked", AQUA)):
        v = g[col].mean()[pol].values
        ax[0].bar(range(3), v, bottom=bot, width=0.55, color=c, label=lab, edgecolor="white", lw=0.8)
        for i in np.flatnonzero(v > 0):
            ax[0].text(i, bot[i] + v[i] / 2, f"{v[i]:.0f}", ha="center", va="center", fontsize=7.5)
        bot += v
    ax[0].set_xticks(range(3), ["Anchor\nall", "Reject\npending", "Anchor\nand mark"])
    ax[0].set_ylabel("Pending records\n(5 devices, mean per run)")
    ax[0].grid(axis="x", visible=False)
    a = d[d.policy == "anchor_all"]
    bars(ax[1], ["Whole\nrun", "During\nattack"], [a.ledger_commit_latency_median_s.mean(),
         a.ledger_commit_latency_during_attack_median_s.mean()], BLUE, "{:.1f}", 0.5)
    ax[1].set_ylabel("Median commit latency (s)")
    fig.legend(*ax[0].get_legend_handles_labels(), ncol=3, loc="upper center", bbox_to_anchor=(0.5, 1.03),
               columnspacing=1, handlelength=1)
    fig.tight_layout(rect=(0, 0, 1, 0.95), w_pad=0.8)
    save(fig, "s3_policies")


def fig_sensitivity():
    d = load("sensitivity")
    if d is None:
        return
    s1, s3 = d[d.sensitivity_family == "s1"], d[d.sensitivity_family == "s3"]
    if s1.batch_size.nunique() < 4:
        print("skip sensitivity: corrected runs not available")
        return
    fig, ax = plt.subplots(2, 1, figsize=(W1, 4.0))
    for k, (b, c) in enumerate(ORD.items()):
        v = s1[s1.batch_size == b].groupby("ledger_profile").detection_delay_s.median()[PROFILES]
        ax[0].bar(np.arange(4) + (k - 1.5) * 0.2, v, width=0.18, color=c, label=f"B = {b}")
    ax[0].set_xticks(range(4), [p.capitalize() for p in PROFILES])
    ax[0].set(ylabel="Median detection delay (s)", xlabel="Simulated ledger profile")
    ax[0].grid(axis="x", visible=False)
    ax[0].legend()
    v = s3[s3.policy == "anchor_all"].groupby("ledger_profile").pending_at_revocation.mean()[PROFILES]
    bars(ax[1], [p.capitalize() for p in PROFILES], v.values, BLUE, "{:.0f}", 0.5)
    ax[1].set(ylabel="Pending records at revocation\n(5 devices, mean per run)", xlabel="Simulated ledger profile")
    fig.tight_layout(h_pad=1)
    save(fig, "sensitivity")


# ---------------------------------------------------------------------- diagrams
def _node(ax, x, y, w, h, title, sub="", fc="#ffffff", ec=BLUE, ls="-"):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0,rounding_size=1.2", fc=fc, ec=ec, lw=0.9, ls=ls))
    ax.text(x + w / 2, y + h / 2 + (1.7 if sub else 0), title, ha="center", va="center", fontsize=8, weight="bold")
    if sub:
        ax.text(x + w / 2, y + h / 2 - 2.2, sub, ha="center", va="center", fontsize=6.8, color=MUTED)


def _arrow(ax, a, b, ls="-"):
    ax.annotate("", b, a, arrowprops={"arrowstyle": "-|>", "color": MUTED, "lw": 0.9, "ls": ls, "shrinkA": 0, "shrinkB": 0})


def fig_diagrams():
    fig, ax = plt.subplots(figsize=(W1, 3.0))
    ax.set(xlim=(0, 100), ylim=(0, 86))
    ax.axis("off")
    _node(ax, 4, 72, 92, 12, "100 simulated devices", "real Ed25519 signature on every record")
    _node(ax, 4, 49, 92, 15, "Gateway (single-server queue model)", "verify, check freshness and policy, score, batch, Merkle root")
    _node(ax, 4, 26, 43, 15, "Simulated ledger", "registry, revocations, roots", ec=ORANGE)
    _node(ax, 53, 26, 43, 15, "Off-chain store", "payloads (in memory)")
    _node(ax, 4, 5, 92, 12, "Auditor", "recomputes each Merkle root and compares it with the ledger")
    for a, b in (((50, 72), (50, 64)), ((25, 49), (25, 41)), ((75, 49), (75, 41)), ((25, 26), (25, 17)), ((75, 26), (75, 17))):
        _arrow(ax, a, b)
    ax.text(27, 44.8, "anchor", fontsize=7, color=MUTED)
    ax.text(77, 44.8, "records", fontsize=7, color=MUTED)
    save(fig, "fig_architecture")
    fig, ax = plt.subplots(figsize=(W1, 2.6))
    ax.set(xlim=(0, 100), ylim=(0, 76))
    ax.axis("off")
    _node(ax, 2, 58, 44, 15, "Workload", "100 devices, fixed seed")
    _node(ax, 54, 58, 44, 15, "Attack injector", "tampering or compromise", ec=ORANGE)
    _node(ax, 2, 31, 58, 17, "Simulated system", "one configuration per run")
    _node(ax, 68, 31, 30, 17, "Ground truth", "attack times", ec=ORANGE)
    _node(ax, 2, 5, 96, 15, "Scoring", "delay, damage window, false positives, cost; 30 seeds per setting")
    for a, b in (((24, 58), (24, 48)), ((58, 58), (58, 48)), ((85, 58), (85, 48)), ((32, 31), (32, 20)), ((85, 31), (85, 20))):
        _arrow(ax, a, b)
    save(fig, "fig_evaluation")


def main():
    for f in (fig_diagrams, fig_s1, fig_s1_variants, fig_s2, fig_s2_profiles, fig_s2_reputation,
              fig_s2_threshold, fig_s3, fig_sensitivity):
        f()
    return 0


if __name__ == "__main__":
    sys.exit(main())

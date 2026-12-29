"""Builds TrustChainPaper_v3.docx in the IEEE A4 template. Table values are read from the raw result CSVs."""
import copy, re
from pathlib import Path
import pandas as pd
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt

V3 = Path(__file__).resolve().parent.parent
RES, FIG = V3 / "Simulation/results", V3 / "Simulation/results/figures"
raw = lambda n: pd.read_csv(RES / n / "runs.csv")
s1, aud, tam, que, s2, rep, s3, sen, bw = map(raw, ("s1", "s1_audit", "s1_tamper", "s1_queue", "s2", "s2_reputation", "s3", "sensitivity", "burst_weight_test"))
C = []
def H1(t): C.append(("Heading 1", t))
def H2(t): C.append(("Heading 2", t))
def P(t): C.append(("Body Text", t))
def F(key, cap): C.append(("fig", key, cap))
def T(key, cap, head, rows, w, note=None): C.append(("tab", key, cap, head, rows, w, note))

REFS = {
 "v1": "“TrustChain-IoT: A Hyperledger Fabric-based gateway framework for verifiable data integrity and auditable access control in the Internet of Things,” companion design paper (v1), 2026, unpublished.",
 "ksh": "N. Kshetri, “Can blockchain strengthen the Internet of Things?” IT Professional, vol. 19, no. 4, pp. 68–72, 2017, doi: 10.1109/MITP.2017.3051335.",
 "fab": "E. Androulaki et al., “Hyperledger Fabric: A distributed operating system for permissioned blockchains,” in Proc. 13th EuroSys Conf. (EuroSys ’18), Porto, Portugal, 2018, pp. 1–15, doi: 10.1145/3190508.3190538.",
 "simpy": "Team SimPy, “SimPy: Discrete event simulation for Python,” version 4.1.1. [Online]. Available: https://simpy.readthedocs.io/",
 "ed": "D. J. Bernstein, N. Duif, T. Lange, P. Schwabe, and B.-Y. Yang, “High-speed high-security signatures,” J. Cryptographic Eng., vol. 2, no. 2, pp. 77–89, 2012, doi: 10.1007/s13389-012-0027-1.",
 "mer": "R. C. Merkle, “A digital signature based on a conventional encryption function,” in Advances in Cryptology—CRYPTO ’87, LNCS 293. Berlin, Germany: Springer, 1988, pp. 369–378, doi: 10.1007/3-540-48184-2_32.",
 "pyca": "Python Cryptographic Authority, “cryptography: Ed25519 signing,” software documentation. [Online]. Available: https://cryptography.io/",
 "wust": "K. Wüst and A. Gervais, “Do you need a blockchain?” in Proc. Crypto Valley Conf. Blockchain Technol. (CVCBT), Zug, Switzerland, 2018, doi: 10.1109/CVCBT.2018.00011.",
}
TITLE = "TrustChain-IoT v2: Simulation-Based Evaluation of a Gateway-Mediated Fabric Framework for Verifiable IoT Data Integrity"
ABSTRACT = ("TrustChain-IoT is a design in which devices sign their records, a gateway checks them and groups them into Merkle trees, and a permissioned ledger stores the tree roots. "
 "This paper evaluates part of that design by simulation. Signatures, hashes and Merkle trees are real; the ledger is a model and no blockchain network was deployed. "
 "Each setting is run with 30 fixed random seeds. Four results stand out. First, batching 100 records per anchor cuts the anchor payload from 133 to 1.3 bytes per record, while the median tamper-detection delay rises from 0.8 to 2.1 s. "
 "Second, a hybrid audit detects all five tamper scenarios in every run, with median delays of 1.4 to 5.6 s. "
 "Third, no revocation strategy wins everywhere. With the default threshold, reputation-based revocation revokes no healthy device in the attack conditions, but it lets through fewer malicious records than a 60 s periodic check only when 30% of sending events are violations. "
 "At 15% and 5% the periodic check is better, and reputation misses 14 of 30 attacks at 5%. A stricter threshold makes reputation faster than the periodic check at 15%, but a threshold that is too strict revokes more than half of the healthy devices. "
 "Fourth, the speed of the ledger dominates the detection delay: it grows from under 1.5 s with a fast ledger to about 7 to 8 s with a congested one. All results depend on the simulated ledger and gateway and must be confirmed on a real network.")
KEYWORDS = "Internet of Things, permissioned blockchain, Merkle tree, discrete-event simulation, tamper detection, device revocation, Hyperledger Fabric"

# ------------------------------------------------------------------ I
H1("Introduction")
P("Internet of Things (IoT) devices send data that other people rely on. Two questions follow: was a record changed after it was sent, and how fast can a hacked device be cut off? Blockchain has been discussed as one way to strengthen IoT security [ksh]. Hyperledger Fabric is a permissioned blockchain, meaning that only known members can take part [fab].")
P("A companion paper (v1) described the TrustChain-IoT design and an evaluation plan, but reported no measurements [v1]. This paper carries out part of that plan with a discrete-event simulator built on SimPy [simpy]. The plan also covers a comparison with a conventional secured database, several gateways, and Fabric endorsement policies. Those parts are not evaluated here.")
P("We use a simulation because it lets us repeat the same attack under many settings with full control of timing. Three parts are real: Ed25519 signatures [ed], computed with the Python cryptography library [pyca]; SHA-256 hashes; and Merkle trees, in which one short root value commits to many records [mer]. The ledger is not real. It is a model of commit time and failures, and no Fabric network was run.")
P("Whether an application needs a blockchain at all depends on who writes data and who is trusted [wust]. We do not settle that question. We measure what the design costs and what it detects. The contributions are: (1) the cost and delay of batching; (2) a comparison of audit strategies and tamper scenarios; (3) a comparison of manual, periodic and reputation-based revocation, including the conditions where reputation loses; and (4) the effect of ledger speed on these results.")

# ------------------------------------------------------------------ II
H1("Test System and Method")
H2("System Under Test")
P("Fig. {arch} shows what is simulated. One hundred devices sign their records. One gateway checks the signature, freshness, counter and policy of each record, updates the reputation of the device, and collects accepted records into a batch. A batch is closed when it holds B records or when T seconds have passed. The gateway then builds a Merkle tree and sends a signed anchor, which contains the root, to the simulated ledger. Payloads stay in an off-chain store.")
P("The auditor recomputes the root from the stored payloads and compares it with the ledger. It does not know when attacks happen. Only the scoring step knows the attack times. The v1 design also includes hardware-protected keys, payload encryption and access control. These are not simulated.")
F("arch", "Simulated system. Orange marks the part that is a model of a blockchain, not a deployed one.")
H2("Experiments")
P("Table {design} lists the experiments. Every setting is repeated with the same 30 seeds (0 to 29). Strategies that are compared share the same workload and attack plan, as shown in Fig. {eval}. We use the paired Wilcoxon signed-rank test, bootstrap 95% confidence intervals and Cliff’s delta (Δ), a measure of effect size from −1 to 1. All p-values are corrected with the Holm method within each family of tests. For revocation, one family covers all attack conditions of an experiment for one metric.")
P("S1 also includes a run without anchoring. It detects no tampering by construction, so it is a check of the scoring and not a competing system.")
T("design", "Experiments (30 seeds per setting)", ["Experiment", "What changes"], [
 ["S1 batching", "B = 1, 10, 50, 100; T = 1, 5, 15, 30 s; 50 rec/s; 600 s"],
 ["S1 audit", "Five audit strategies, pre-anchoring tampering only"],
 ["S1 tampering", "Five tamper scenarios, hybrid audit"],
 ["S1 load", "50, 100, 200, 500 rec/s; 300 s"],
 ["S2 main", "Manual, periodic and reputation revocation; 600 s. S2-a: 30% violations; S2-b: 5%; S2-d: 15%; S2-c: no attack"],
 ["S2 threshold", "S2-d with τ = 0.3 to 0.9"],
 ["S2 sweep", "Scoring method and threshold type; 450 s; burst weight 0.5"],
 ["S2 profiles", "Seven attack profiles; 450 s; α = 0.85"],
 ["S3 combined", "Three policies for pending records, five hacked devices, slow ledger"],
 ["Sensitivity", "Four ledger profiles, with all four B values for S1 and all policies for S3"]], [1250, 3630])
F("eval", "Evaluation logic. The system never sees the ground truth.")
H2("Ledger and Gateway Models")
P("The commit time of each anchor is drawn from a log-normal distribution. Four profiles are used: fast (median 0.2 s, σ = 0.3, no failures), normal (0.8 s, σ = 0.5, no failures), slow (3.0 s, σ = 0.8, 2% failed attempts) and congested (6.0 s, σ = 1.0, 15% failed attempts). A failed attempt is retried after 0.5 s, up to three times. These values are assumptions, not measurements of Fabric.")
P("S1 batching and S2 use the normal profile. S3 uses the slow profile with 3% failed attempts; between 180 and 460 s its median commit time is multiplied by four and 8% of attempts fail.")
P("The gateway is a single server with a constant service time and a limited queue. In the main S1, S2 and S3 runs it serves 200 rec/s and holds 500 waiting records. The load experiment uses a smaller gateway: 150 rec/s, a queue of 200, and one retry.")
H2("Attacks and Revocation Strategies")
P("The violation rate is the chance that a sending event of the hacked device is a violation. A burst violation sends eight records at once, so at a 30% rate about 54% of the records sent belong to a violation. Healthy devices also cause occasional violations: 1% of events in S2-a, S2-b and S2-d, and between 1% and 5%, depending on the device, in S2-c and in the sweep.")
P("The gateway gives each record a severity v between 0 and 1. If a record breaks several rules, the largest weight counts. The reputation score S is an exponentially weighted moving average (EWMA):")
C.append(("equation", "S(t) = α S(t − 1) + (1 − α)(1 − v)"))
P("A device is revoked when S falls below the threshold τ. The default is α = 0.9 and τ = 0.6. The sweep also tests the average of the last 20 observations (sliding window) and an adaptive threshold, equal to the fleet mean minus two standard deviations and kept between 0.3 and 0.9.")
P("The other two strategies use the same violation signal. Periodic revocation adds up severities every 60 s and revokes a device that reaches 3. In manual revocation, an operator is alerted when the sum over 300 s reaches 3, and reacts after a random delay with a mean of 120 s (100 s in the sweep and the profiles). A second operator misses each alert with a chance of 50%.")
H2("Metrics")
P("Detection delay is the time from the first tamper event to the first audit that finds it. The damage window W is the time from compromise to revocation. It exists only for attacks that end in revocation, so a method that misses hard cases can look faster than it is. For this reason we also report the malicious records accepted, which counts every run. An attack counts as detected when at least one hacked device is revoked. A false positive is a healthy device that is revoked. A device revoked before it was compromised also counts as a false positive, not as a detection. Commit latency runs from the closing of a batch to its commit and includes retries.")

# ------------------------------------------------------------------ III
H1("Results")
H2("Batching")
m = s1[s1.baseline == 0]
def bt(b, col, f, agg="median"):
    x = [getattr(m[(m.batch_size == b) & (m.interval_s == t)][col], agg)() for t in (1, 5)]
    a, c = (format(v, f) for v in x)
    return a if a == c else f"{a} / {c}"
T("batch", "Batching at 50 rec/s, normal ledger", ["B", "Payload per record (bytes)", "Median delay (s)", "Commit p50 (s)", "Commit p95 (s)"],
  [[str(b), bt(b, "ledger_bytes_per_record", ".1f", "mean"), bt(b, "detection_delay_s", ".2f"),
    format(m[(m.batch_size == b) & (m.interval_s == 5)].anchor_latency_p50_s.mean(), ".2f"),
    format(m[(m.batch_size == b) & (m.interval_s == 5)].anchor_latency_p95_s.mean(), ".2f")] for b in (1, 10, 50, 100)],
  [500, 1330, 1250, 900, 900], "Two values: T = 1 s / T = 5 s or more. Commit times are for T = 5 s or more.")
P("Table {batch} gives the main numbers. With B = 1, each record needs an anchor of 133 bytes: 69 bytes of content, including the 32-byte root, and a 64-byte signature. With B = 100 this falls to 1.3 bytes per record, a 100-fold cut (p < 0.001, Δ = −1). This is only the anchor payload. A real Fabric transaction adds its own overhead.")
P("The price is time. A record waits until its batch is closed, so the median detection delay rises from 0.76 s to 2.10 s (p < 0.001, Δ = 0.86). With T = 1 s, batches close after about 50 records even when B = 100. The delays for B = 50 and B = 100 are then close, and their 95% confidence intervals overlap.")
P("Several of the 16 settings are duplicates. At 50 rec/s a batch of 100 fills in about 2 s, so T = 5, 15 and 30 s give identical runs, and T has no effect at all for B = 1 and B = 10. Accepted throughput stays at 50 rec/s (Fig. {thr}), as expected below the capacity of the gateway. Fig. {delay} shows the delay and Fig. {pareto} the trade-off. No setting has both the lowest cost and the lowest delay. Commit latency (Fig. {lat}) does not depend on B because the model draws it per anchor.")
F("thr", "Accepted throughput. The two lines overlap.")
F("delay", "Median tamper-detection delay by batch size and interval.")
F("pareto", "Cost against delay for the settings that differ. T is in seconds; for B = 1 and B = 10 it has no effect.")
F("lat", "95th percentile of simulated commit latency.")
H2("Tamper Scenarios and Audit Strategies")
def tr(d, col, k, lab):
    g = d[d[col] == k]
    return [lab, f"{int(g.detected.sum())}/30", f"{g.detection_delay_s.median():.1f}", f"{g.audit_cpu_ms.mean()/1000:.1f}"]
T("tamper", "Tamper scenarios under the hybrid audit", ["Scenario", "Detected", "Median delay (s)", "Audit CPU (s)"],
  [tr(tam, "tamper_scenario", k, l) for k, l in (("pre_anchoring", "Pre-anchoring"), ("selective", "Selective (one field)"), ("historical", "Historical"), ("multiple", "Multiple records"), ("repeated", "Repeated"))], [1900, 900, 1100, 980])
P("The hybrid audit checks each anchor when it commits and re-checks everything every 10 s. It found all five kinds of tampering in all 30 runs (Table {tamper}, Fig. {tam}). Changes made before the anchor commits are found in about 1.4 to 1.5 s. Changes made to records that are already anchored wait for the next re-check, so the median is about 5 to 6 s.")
F("tam", "Detection delay by tamper scenario, hybrid audit.")
T("audit", "Audit strategies, pre-anchoring tampering only", ["Strategy", "Detected", "Median delay (s)", "Audit CPU (s)"],
  [tr(aud, "audit_strategy", k, l) for k, l in (("verify_after_commit", "At commit"), ("hybrid", "Hybrid"), ("periodic_full", "Periodic full, 10 s"), ("random_sampling", "Sampling, 10%"), ("on_demand", "On demand"))], [1900, 900, 1100, 980])
P("Table {audit} and Fig. {aud} compare audit strategies on pre-anchoring tampering only. Checking at commit is cheap and fast, but by design it cannot find changes made after the commit. Sampling 10% of the records missed 3 of 30 attacks and needed a median of 68 s. The on-demand audit runs only at 300 and 480 s, so its delay reflects that schedule. The hybrid audit uses about 26 times more CPU time than the check at commit (p < 0.001) and is the only strategy tested that combines a check at commit with later re-checks. CPU times come from one computer and are useful only for comparison.")
F("aud", "Audit strategies: delay and CPU time.")
H2("Gateway Load")
q = que.groupby("lambda_global")
T("queue", "Gateway load (150 rec/s, queue of 200)", ["Nominal load", "Offered (rec/s)", "Accepted (rec/s)", "Dropped", "Mean wait (s)"],
  [[str(int(k)), f"{g.offered_rate_rec_s.mean():.0f}", f"{g.throughput_rec_s.mean():.0f}", f"{100*g.drop_rate.mean():.1f}%", f"{g.queue_wait_mean_s.mean():.3f}"] for k, g in q], [900, 1000, 1080, 900, 1000],
  "Offered load is below nominal at 200 and 500 because devices pause while they retry.")
P("Below 150 rec/s nothing is lost. Above it, the gateway accepts 150 rec/s and drops the rest (Table {queue}, Fig. {que}). The queue then stays full, so the wait is close to 200/150 = 1.33 s, as expected for a queue with constant service time and limited space (M/D/1/K). The value 150 rec/s is a setting of the model. The result shows how the gateway behaves under overload, not how fast a real gateway is.")
F("que", "Accepted and dropped records by nominal load.")
H2("Revocation: Main Comparison")
def rv(sub, st, prof, lab):
    g = s2[(s2.subscenario == sub) & (s2.strategy == st)]
    if prof: g = g[g.manual_profile == prof]
    att = sub != "s2c"
    return [lab, f"{int(g.detected.sum())}/30" if att else "–", f"{g.malicious_accepted.mean():.1f}" if att else "–",
            f"{g.damage_window_s.mean():.1f}" if att else "–", f"{100*g.fp_rate.mean():.1f}%"]
rows = []
for sub, lab in (("s2a", "S2-a: 30% violations"), ("s2d", "S2-d: 15% violations"), ("s2b", "S2-b: 5% violations"), ("s2c", "S2-c: no attack, noisier healthy devices")):
    rows.append([lab])
    rows += [rv(sub, "reputation", None, "Reputation"), rv(sub, "periodic", None, "Periodic, 60 s"), rv(sub, "manual", "normal", "Manual"), rv(sub, "manual", "missed", "Manual, misses alerts")]
T("rev", "Revocation strategies in all four conditions", ["Strategy", "Detected", "Malicious accepted", "Mean W (s)", "False positives"], rows, [1440, 860, 960, 740, 880],
  "Reputation: EWMA, α = 0.9, τ = 0.6. W covers detected attacks only, so rows with different detection counts are not directly comparable.")
P("Table {rev} and Fig. {dam} show that the best strategy depends on the attack. In S2-a, where violations are frequent, reputation accepts fewer malicious records than the periodic check (24.6 against 32.5, p = 0.045, Δ = −0.42). Its mean damage window is also shorter (38.3 against 47.9 s), but this difference is not significant after correction (p = 0.063).")
P("At lower rates the order reverses. In S2-d the periodic check has about half the damage window of reputation (51.9 against 107.2 s, p = 0.031) and accepts about half as many malicious records (p = 0.009). In S2-b, reputation detects only 16 of 30 attacks, against 28 for the periodic check and 29 for the operator, and accepts about twice as many malicious records as the periodic check (147.9 against 76.0, p < 0.001).")
P("The reason is how the score works. Clean records push it back up, so rare violations are forgotten before it reaches the threshold. The periodic check adds violations up and does not subtract clean records. The same property gives reputation its main strength: it revoked no healthy device in the three attack conditions and 0.1% of them in S2-c, where the periodic check revoked 14.2% and the operator 66.8%.")
P("Compared with the normal operator, reputation has a much shorter damage window in S2-a (p < 0.001, Δ = −0.87). In S2-d the difference is not significant (p = 0.168), and in S2-b the operator accepts fewer malicious records (p = 0.012).")
F("dam", "Mean damage window (detected attacks only) and detection rate by violation rate.")
H2("Revocation: Choice of Threshold")
P("Fig. {roc} repeats S2-d with seven thresholds. With τ = 0.3, only 3 of 30 attacks are detected. With τ = 0.7, reputation accepts fewer malicious records than the periodic check (24.9 against 31.6, p = 0.039), while the difference in W is not significant (p = 0.122). With τ = 0.8, W falls to 28.9 s against 51.9 s (p < 0.001), and 0.5% of healthy devices are revoked, against 1.1% for the periodic check. With τ = 0.9, W falls to 15.5 s, but 58% of healthy devices are revoked.")
P("The default τ = 0.6 is therefore too low for this attack, and the useful range is narrow. These thresholds were compared on the same seeds that show the benefit, so τ = 0.8 is a candidate to test on new data and not a recommended setting.")
F("roc", "Effect of the threshold in S2-d. W covers detected attacks only.")
H2("Revocation: Scoring Method")
P("The sweep (Fig. {rep}) uses shorter runs, noisier healthy devices and a burst weight of 0.5. Its values should not be compared directly with Table {rev}. With a fixed τ = 0.6, the periodic check has a shorter W than EWMA (p = 0.022). With τ = 0.7, EWMA is faster (mean 28.2 s, p = 0.004) and still revokes no healthy device. The sliding window is slower at both fixed thresholds and detects 23 and 29 of 30 attacks.")
P("Adaptive thresholds react fastest, with median windows of 10.1 s (EWMA) and 12.6 s (sliding window), but in S2-c they revoke 26% and 17% of healthy devices. In S2-a they also revoked the target device before it was compromised in 6 and 2 of the 30 runs. Those runs count as false positives.")
F("rep", "Sweep: median damage window and healthy devices revoked.")
b = bw.groupby("variant").damage_window_s
bl = ["main", "main, burst weight 0.5", "main, sweep timing", "main, mixed benign rate", "sweep", "sweep, burst weight 1.0"]
T("cause", "One-factor test: EWMA, τ = 0.6, S2-a", ["Settings", "Mean W (s)", "Median W (s)"],
  [[k[0].upper() + k[1:], f"{b.mean()[k]:.1f}", f"{b.median()[k]:.1f}"] for k in bl], [2600, 1140, 1140])
P("The same EWMA setting has a mean W of 38.3 s in the main runs and 85.5 s in the sweep. Table {cause} changes one factor at a time. The burst weight explains the gap: lowering it from 1.0 to 0.5 in the main runs raises W to 106.0 s, and raising it to 1.0 in the sweep lowers W to 31.8 s. Run timing and the healthy-device violation rate have little effect. The severity weights therefore matter as much as the threshold and must be reported with it.")
H2("Revocation: Attack Profiles")
P("Fig. {prof} covers seven other attack profiles with α = 0.85, a setting that reacts faster than the default. In three of them, 2%, 5% or 10% of the fleet is hacked with a violation rate of 15%. Reputation has a shorter W than the periodic check for 5% (p = 0.007) and 10% (p < 0.001) of the fleet, for coordinated attacks (p < 0.001) and for intermittent attacks (p = 0.036). There is no clear difference for 2% of the fleet or for the gradual attack (both p = 0.657). For malicious records accepted, only the 10% case remains significant (p < 0.001).")
P("In the intermittent attack, every attack begins with an active phase of 20 s. In 70% of the runs the device is revoked within that phase. In the others it is caught in a later active phase, which explains a median of 14 s and a mean of 40 s. In the coordinated attack every run counts as detected, but only 96% of the hacked devices are revoked.")
P("The low-intensity attack has a violation rate of 1%, the same as healthy devices. The violation rate alone therefore cannot separate the two. All strategies found it in only 7 to 9 of 30 runs.")
F("prof", "Attack profiles, α = 0.85. W covers detected attacks only.")
H2("Records in Flight During Revocation")
T("s3", "Pending records at revocation (total of five devices, mean per run)", ["Policy", "Anchored", "Rejected", "Marked"],
  [[l] + [f"{s3[s3.policy == k][c].mean():.1f}" for c in ("pending_anchored", "pending_rejected", "pending_marked")] for k, l in (("anchor_all", "Anchor all"), ("reject_pending", "Reject pending"), ("anchor_mark_revoked", "Anchor and mark"))], [1900, 1000, 990, 990])
P("When a device is revoked, some of its records are still waiting in an open batch or in an anchor that has not committed. In S3, five hacked devices have about 83 such records in total (Table {s3}, Fig. {pol}). “Anchor all” stores them as normal data. “Reject pending” removes the 22.5 records in the open batch, but the 60.3 already in a closed batch are still anchored. “Anchor and mark” stores all of them with a flag that shows that the source was revoked.")
P("The policy does not change how many malicious records were accepted before revocation: 134.6 per run in total for the five devices, under every policy. That number depends on how fast the devices are revoked. The median commit latency is 5.9 s over the whole run and 12.8 s during the attack. The model needed about 34 retries per run, and no anchor failed for good. All anchors passed the final integrity check, after about 300,000 record checks per run over repeated audits of about 29,000 records.")
F("pol", "Pending records by policy, and simulated commit latency.")
H2("Effect of Ledger Speed")
g1 = sen[sen.sensitivity_family == "s1"]; g3 = sen[(sen.sensitivity_family == "s3")]
pr = ["fast", "normal", "slow", "congested"]
T("sens", "Median detection delay (s) by ledger profile", ["Profile", "B = 1", "B = 10", "B = 50", "B = 100"],
  [[p.capitalize()] + [f"{g1[(g1.ledger_profile == p) & (g1.batch_size == k)].detection_delay_s.median():.2f}" for k in (1, 10, 50, 100)] for p in pr], [1280, 900, 900, 900, 900], "T = 15 s. Tampering was detected in all runs.")
T("pend", "S3 pending records by ledger profile (five devices, mean per run)", ["Profile", "Pending", "Rejected under “reject pending”", "Commit p50 (s)"],
  [[p.capitalize(), f"{g3[(g3.ledger_profile == p) & (g3.policy == 'anchor_all')].pending_at_revocation.mean():.1f}", f"{g3[(g3.ledger_profile == p) & (g3.policy == 'reject_pending')].pending_rejected.mean():.1f}",
    f"{g3[(g3.ledger_profile == p) & (g3.policy == 'anchor_all')].ledger_commit_latency_median_s.mean():.2f}"] for p in pr], [1280, 1000, 1500, 1100])
P("We repeated S1 batching and S3 with all four ledger profiles. S2 was not repeated. Throughput stays at 50 rec/s and all tampering is detected in every run, but the delay changes a lot (Table {sens}, Fig. {sen}). With the fast and normal profiles, larger batches are slower to check. With the slow and congested profiles there is no consistent order, because the commit time is larger than the time spent waiting for a batch. The saving in anchor payload is the same under every profile.")
P("In the congested profile some anchors failed even after three retries: on average 15.9 per run with B = 1 and 0.2 with B = 100. That is about 0.05% of anchors, which matches four failed attempts in a row at 15% each. Those batches have no proof on the ledger.")
P("A slower ledger also leaves more records in flight at revocation: 28 with the fast profile and 64 with the congested one (Table {pend}). These counts are lower than the 83 in Table {s3} because these runs start the attack earlier and have no slowdown period.")
F("sen", "Effect of the ledger profile on detection delay (top) and on pending records (bottom).")

# ------------------------------------------------------------------ IV
H1("Discussion")
P("Batching. If an alarm within a few seconds is acceptable, B = 100 gives almost all of the saving for about 1.3 s of extra median delay on a normal ledger. If the ledger is slow, the batch size matters little for delay, and large batches also mean fewer transactions that can fail.")
P("Revocation. Reputation is a good choice when false alarms are costly and attacks are intense. The periodic check is safer against attacks with a low violation rate. The two could be combined, with reputation for fast reaction and periodic counting for slow attacks. We did not test this combination.")
P("Pending records. “Anchor and mark” keeps the full history and warns the reader. However, in the current code the mark is added after the gateway signs the anchor, so the signature does not protect the mark. This should be corrected before real use.")
P("Trust in the gateway. A hacked gateway could change a record after checking it and before building the Merkle tree. The auditor recomputes hashes and roots only. It checks neither the device signatures nor the signature of the gateway on the anchor, so it would not notice. Checking the device signatures during audits would close this gap at a higher CPU cost. Rejected or dropped records also leave no trace on the ledger.")

# ------------------------------------------------------------------ V
H1("Limitations")
P("First, the ledger is a model. Its commit times and failure rates are assumptions, and prototype code for Fabric exists in the project but has not been run. Second, there is one gateway with one server. Several gateways, parallel checks and network delays are not modeled. Third, the design is not compared with a conventional secured database. Fourth, traffic is a steady random stream of 50 rec/s in all experiments except the load test, and traffic bursts were not tested. Fifth, reputation settings were explored on a small grid, and results depend on the severity weights. Sixth, only the violation types built into the simulator are covered. A hacked device that sends false but well-formed values would not be noticed. Finally, CPU times come from one computer.")

# ------------------------------------------------------------------ VI
H1("Conclusion")
P("We evaluated part of the TrustChain-IoT design by simulation, with real cryptography and a simulated ledger. Batching cuts the anchor payload by a factor of 100 and adds about 1.3 s to the median detection delay on a normal ledger. A hybrid audit finds all five tested kinds of tampering, with median delays of 1.4 to 5.6 s.")
P("Reputation-based revocation is not better in general. With default settings it accepts fewer malicious records than a periodic check at a 30% violation rate, is worse at 15% and 5%, and revokes almost no healthy devices. The threshold and the severity weights change this picture strongly. Ledger speed sets the detection delay when the ledger is slow. The next steps are to run the same experiments on a real Fabric network, to compare them with a conventional secured database, and to test a combined revocation strategy on new seeds.")

# ================================================================== build
FILES = {"arch": "fig_architecture", "eval": "fig_evaluation", "thr": "s1_throughput", "delay": "s1_detection_delay", "pareto": "s1_pareto", "lat": "s1_anchor_latency",
         "tam": "s1_tamper_scenarios", "aud": "s1_audit_strategies", "que": "s1_queue_loads", "dam": "s2_damage_window", "roc": "s2_roc", "rep": "s2_reputation",
         "prof": "s2_profiles", "pol": "s3_policies", "sen": "sensitivity"}
ROM = "I II III IV V VI VII VIII IX X XI XII".split()
num, nf, nt = {}, 0, 0
for c in C:
    if c[0] == "fig": nf += 1; num[c[1]] = str(nf)
    if c[0] == "tab": nt += 1; num[c[1]] = ROM[nt - 1]
order, used = [], set()
def res(t):
    def ref(mm):
        k = mm[1]
        if k not in order: order.append(k)
        return f"[{order.index(k) + 1}]"
    t = re.sub(r"\{(\w+)\}", lambda mm: used.add(mm[1]) or num[mm[1]], t)
    return re.sub(r"\[(%s)\]" % "|".join(REFS), ref, t)

doc = Document(Path(__file__).parent / "template_ieee_a4.docx")
body = doc.element.body
sects = [p for p in body.iter(qn("w:sectPr"))]
first, two = copy.deepcopy(sects[0]), copy.deepcopy(sects[-2])
for e in list(body): body.remove(e)
body.append(two)
def para(style, text="", **k):
    p = doc.add_paragraph(style=style)
    if text: p.add_run(text)
    return p
para("paper title", TITLE)
para("Author", "Anonymous Author(s)")
p = para("Author"); p._p.get_or_add_pPr().append(first)
def lead(style, a, t):
    p = para(style); r = p.add_run(a + "—"); r.italic = True; p.add_run(t)
lead("Abstract", "Abstract", ABSTRACT); lead("Keywords", "Keywords", KEYWORDS)
def width(cell, w):
    cell.width = Pt(w / 20)
def table(c):
    _, key, cap, head, rows, w, note = c
    p = para("table head", cap); p.paragraph_format.keep_with_next = True
    t = doc.add_table(rows=0, cols=len(head)); t.alignment = 1; t.autofit = False
    b = OxmlElement("w:tblBorders")
    for s in ("top", "left", "bottom", "right", "insideH", "insideV"):
        e = OxmlElement("w:" + s); e.set(qn("w:val"), "single"); e.set(qn("w:sz"), "2"); e.set(qn("w:color"), "auto"); b.append(e)
    lay = t._tbl.tblPr.find(qn("w:tblLayout")); lay.addprevious(b)
    for i, r in enumerate([head] + rows):
        cells = t.add_row().cells
        trp = t.rows[-1]._tr.get_or_add_trPr(); e = OxmlElement("w:cantSplit"); trp.append(e)
        if i == 0: trp.append(OxmlElement("w:tblHeader"))
        if len(r) == 1:
            tr_ = t.rows[-1]._tr
            for x_ in tr_.tc_lst[1:]: tr_.remove(x_)
            cells[0]._tc.get_or_add_tcPr().get_or_add_gridSpan().val = len(head); width(cells[0], sum(w)); cells = cells[:1]
        for j, (cell, x) in enumerate(zip(cells, r)):
            if len(r) > 1: width(cell, w[j])
            cell.vertical_alignment = 1
            q = cell.paragraphs[0]; q.style = doc.styles["table col head" if i == 0 else "table col subhead" if len(r) == 1 else "table copy"]
            q.add_run(x); q.alignment = WD_ALIGN_PARAGRAPH.LEFT if (j == 0 and i > 0) or (len(head) == 2) else WD_ALIGN_PARAGRAPH.CENTER
            q.paragraph_format.keep_with_next = i < len(rows) or bool(note)
    for gc, x in zip(t._tbl.tblGrid.gridCol_lst, w): gc.set(qn("w:w"), str(x))
    if note:
        q = para("table footnote"); q.add_run(note)
        ppr = q._p.get_or_add_pPr(); n = OxmlElement("w:numPr"); d = OxmlElement("w:numId"); d.set(qn("w:val"), "0"); n.append(d); ppr.append(n)
        q.alignment = WD_ALIGN_PARAGRAPH.LEFT; q.paragraph_format.left_indent = q.paragraph_format.first_line_indent = Pt(0)
    q = para("Body Text"); q.paragraph_format.space_after = Pt(0); q.paragraph_format.line_spacing = Pt(6)
for c in C:
    if c[0] == "fig":
        q = doc.add_paragraph(); q.alignment = 1; q.paragraph_format.keep_with_next = True; q.paragraph_format.space_before = Pt(6)
        q.add_run().add_picture(str(FIG / (FILES[c[1]] + ".png")), width=Inches(3.36))
        pic = q._p.find(".//" + qn("wp:docPr")); pic.set("descr", c[2])
        para("figure caption", c[2])
    elif c[0] == "tab": table(c)
    elif c[0] == "equation":
        q = para("equation"); r = q.add_run("\t" + c[1] + "\t(1)"); r.font.name = "Times New Roman"
        r._r.rPr.rFonts.set(qn("w:hAnsi"), "Times New Roman"); r._r.rPr.rFonts.set(qn("w:cs"), "Times New Roman")
    else: para(c[0], res(c[1]))
assert not set(num) - used, set(num) - used
assert set(order) == set(REFS), set(REFS) - set(order)
para("Heading 5", "References")
for k in order: para("references", REFS[k])
body.append(two)
doc.core_properties.title = TITLE; doc.core_properties.author = ""; doc.core_properties.comments = ""; doc.core_properties.last_modified_by = ""
out = V3 / "TrustChainPaper_v3.docx"; doc.save(out)
print("saved", out.name, "| figures", nf, "tables", nt, "refs", len(order), "| abstract words", len(ABSTRACT.split()))
print("footers:", [p.text for s in doc.sections for f in (s.footer, s.first_page_footer) for p in f.paragraphs if p.text])

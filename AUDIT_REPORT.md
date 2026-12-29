# TrustChain-IoT v2: audit report (step 1)

Date: 29 December 2026. Status: **approved; the fixes are in this `v3` folder.** The text below is the original audit, written before the fixes.

- Paper text audited: `pdfx/build_paper_v2.js` (line numbers below as "paper L…"), compared with `TrustChainPaper_v2.docx`.
- Correction lists used: `TrustChain_corrections.md`, the v2.1 review, and "figures 11 et 13 et points restants".
- Column "Listed": Yes = already in one of those lists, Part = partly, New = found in this audit.

## What was checked

| Check | Result |
|---|---|
| Rerun of seed 28 in the 8 main experiments (83 runs; S1 with T = 15 and 30 s skipped) | Identical to the committed CSVs, CPU timings excluded. The sensitivity experiment was not rerun. |
| Summary tables regenerated from the committed raw data | All 10 summary CSVs identical |
| Paper tables recomputed from raw data | Values in Tables 2 to 8 match, apart from the wording and labelling errors below |
| Test suite | 49 passed, 2 failed (backend API tests). One of the two passes when run alone; the other was not rechecked. |
| Project files | Unchanged; all runs used scratch copies |

## A. Critical: affects a conclusion

| ID | Location | Error | Evidence | Proposed fix | Listed |
|---|---|---|---|---|---|
| A1 | Abstract, 3.4, 4, 6 | Only the condition that favours reputation is reported. S2-b, S2-c and S2-d were run, but their strategy comparison is missing. | Mean W, reputation vs periodic: S2-a 38.3 vs 47.9 s; **S2-d 107.2 vs 51.9 s** (p = 0.006, uncorrected); **S2-b, detected by both, 186.0 vs 96.5 s** (p = 0.013, uncorrected). S2-b detection: reputation 16/30, periodic 28/30, manual 29/30. | Report all four conditions. Conclude: reputation is faster only for high-rate attacks and has the fewest false positives; periodic is better at 5% and 15%. | Part |
| A2 | 3.4, Fig. 11, `s2_revocation.py` scoring | Devices revoked **before** compromise count as detections with negative damage windows. | 21 rows in the sweep. EWMA adaptive: 6 of 30 seeds; median 8.0 s becomes 10.1 s and the mean goes from -11.0 to 11.8 s without them. Worst value -163.9 s. | Count these as false positives, exclude them from W, report their number. Rerun the sweep. | New |
| A3 | `gateway.py` L339 | The sliding window starts empty, so one violation in a device's first record gives score 0 and immediate revocation. | From the code; seed 28 is revoked at 8.9 s, long before compromise at 172.8 s. | Require a minimum number of observations (or prefill with 1.0). Rerun the sweep. | New |
| A4 | 3.6 (paper L384) | "Every headline number was re-run" and "the ranking of B values is the same" are unsupported. | `sensitivity.py` runs S1 only at B = 50, T = 15, plus S3. S2 is never run. | Add B = 1, 10, 100 to the sensitivity run, or delete the claim. | New |
| A5 | 2.4 vs 3.6 | Failure rates used differ from those stated (slow 2%, congested 15%). | `sensitivity.py` L59 and L75: S1 slow 0%, congested 5%; S3 slow and congested 3%. | Use the stated profiles and rerun, or state the real values. | New |
| A6 | Fig. 2, 2.3 | The figure shows an MQTT + TLS + database baseline and attacks A1 to A7. Neither is in the simulation. | The only baseline is "no anchoring", with 0% detection by construction. | Redraw the figure from what the code does. | New |
| A7 | Abstract, 1, 6 | "Runs that plan" and "closes that gap" overclaim. | v1 also plans the MQTT baseline, gateway count and endorsement policy. None is evaluated. | Say "part of the plan" and list what was not evaluated. | New |

## B. Major: wrong or misleading statement

| ID | Location | Error | Evidence | Proposed fix | Listed |
|---|---|---|---|---|---|
| B1 | 3.1 (paper L253) | Gateway rate given as 150 rec/s for the main S1 runs. | Config: 200 rec/s, queue 500. The 150 / 200 setting is only in the queue experiment. | Give both settings. | New |
| B2 | 3.5, Table 7 | "The compromised device" and "records of the device". | S3 has **five** compromised devices; 82.9 pending and 134.6 accepted are totals over the five. | Correct the wording. | New |
| B3 | 3.4 (paper L357) | Explanation of the intermittent attack is wrong. | In the code every attack starts in an "on" phase. 70% of runs are revoked in the first 20 s; the others wait for a later "on" phase. | Rewrite the explanation. | Part |
| B4 | `s3_combined.py`, `s2_revocation.py` | Ledger retries and failed anchors are always reported as 0. | The collector is never connected to `on_seal`. S3 is configured with 3% and 8% failures. Latencies do include retries. | Connect the collector; rerun S3 to fill these columns. | New |
| B5 | Fig. 11 and 12, `analyze.py` L543-547 | The current script labels every bar "None" (Fig. 11), uses French labels, calls sliding window "EWMA" and drops the condition name. The paper still shows older images with "nan". | Regenerated figure inspected. | Rewrite labels; plot the false-positive rate for S2-c. | Part |
| B6 | Fig. 13 | One point only, described as a trade-off curve. | S2-d was run only at tau = 0.6. | Run tau = 0.3 to 0.9 on S2-d, or remove the figure and sentence. | Yes |
| B7 | 3.4, Fig. 11 | Adaptive results at tau = 0.6 and 0.7 are shown as two settings. | They are identical: the adaptive mode ignores tau. | Show once. | New |
| B8 | 3.5 | "About 300,000 records verified". | About 29,000 distinct records, re-checked over 20 audits. | Say "about 300,000 record checks". | New |
| B9 | 1, 2.3, 4, 6; reference [1] | v2 cites v1 for a Fabric prototype and calls it "real". | v1 states "No implementation is claimed". The repository has prototype code but no Fabric results, and its docs say it was not executed. | Say "prototype code exists; it has not been run". Remove the v1 citation there. | New |
| B10 | Abstract | Delays of 1.4 to 5.6 s "depending on the audit strategy". | They depend on the tamper **scenario**, under the hybrid audit. By strategy the range is 1.4 to 95.9 s. | Correct. | New |
| B11 | 3.2, Table 4 | The audit comparison tests only pre-anchoring tampering, which is not stated clearly. | `s1_audit_strategies.yaml`. | State it; present "cannot see historical tampering" as a design property. | New |
| B12 | 2.2, 3.4 | "30% of its records violating". | 30% is per sending event. A burst sends 8 records, so about 54% of records belong to a violation event. | Define it correctly. | New |
| B13 | Table 1 | S2-c "3% benign violations". | The code draws 1% to 5% per device; the 3% setting is ignored. The sweep does the same. | Correct the text. | New |
| B14 | 3.4, 4 | The low-intensity attack is described as missed because it is slow. | Its 1% violation rate equals the benign rate, so it cannot be told apart by rate. Reputation also misses 14/30 at 5% (S2-b). | Explain this limit. | New |
| B15 | 3.4 | Reason given for 38.3 vs 85.5 s is not proven. | Burst weight, timing, benign rate and gateway queue all differ. The one-factor test has no result yet. | Finish the test, then state the measured cause. | Yes |
| B16 | 3.6 | Pending counts (28 to 62) have no table or figure. | Values are in the raw data. | Add a table. | Yes |
| B17 | Fig. 1 | Shows TPM keys, encrypted payloads and access control as "the system under test". | None is simulated. | Mark as "design only" or remove. | New |

## C. Minor

| ID | Location | Error | Proposed fix | Listed |
|---|---|---|---|---|
| C1 | 3.1, Figs. 3 to 6 | T has no effect for T >= 5 s, and none at all for B = 1 and 10, so several of the 16 settings are duplicates. | State it; compare unique settings only. | New |
| C2 | 2.4 | Severity described as a "weighted score". The code takes the **maximum** weight. | Correct. | New |
| C3 | 4 (paper L412) | "Two backpressure retries": the overload experiment uses one. | Correct. | New |
| C4 | 5 | "Poisson at 50 rec/s plus bursts": no traffic bursts were run, and the queue test goes up to 500. | Correct. | New |
| C5 | 2.4 | S3 base failure rate is 3%, not the slow profile's 2%. | Correct. | New |
| C6 | Table 5 | Real offered load is 197 and 464 rec/s, because devices pause while retrying. | Add a column or note. | New |
| C7 | 3.2 | 5.65 s is written as 5.6 s. | Use one rounding. | New |
| C8 | Fig. 15 right | Profiles in alphabetical order, joined by lines, and the three policies overlap. | Order fast to congested; use bars. | New |
| C9 | Fig. 14 | Legend hides data; the caption promises latency "during the attack", which is not plotted. | Fix plot or caption. | New |
| C10 | Fig. 5 | Overlapping labels. | Label unique points. | New |
| C11 | 3.4 | "Detected" means at least one device revoked. For the coordinated attack, 96% of devices are. | Define; report both. | New |
| C12 | 2.1, 4 | The auditor checks neither device signatures (stated) nor the gateway's anchor signature (not stated). The "revoked" mark is added after signing and is not covered by the signature. | State as limitations. | Part |
| C13 | `s1_batch_interval.py` L192 | Returns one value where two are expected; would crash if tampering came before any record. | Fix. | New |
| C14 | `s3_combined.yaml` L1 | Stray text "make backend" creates a meaningless setting. | Remove. | New |
| C15 | 1 | "Takes months" and "hours of traffic into seconds" have no support. | Reword. | New |
| C16 | 3.3 | Raw LaTeX (`$1/\mu$`) would print as text. | Use normal characters. | New |
| C17 | Word file | Older than its script: M/M/1/K and the wrong Fabric reference. | Build from the corrected script. The code confirms M/D/1/K. | Yes |

## D. References

| Ref | Finding | Status |
|---|---|---|
| Androulaki 2018 | Title, venue and DOI are right. **The author list in the script is wrong**: most names are not authors. The real paper has 21 authors. | Fix |
| Kshetri 2017 | Exists; vol. 19, no. 4, pp. 68-72. | OK |
| Merkle 1988 | Exists; pp. 369-378. | OK |
| Bernstein 2012 | Exists; pp. 77-89. Names all five authors in IEEE style. | Complete the list |
| Wüst and Gervais 2018 | Exists; starts on p. 45. End page not confirmed. | Check |
| SimPy | Exists. Version 4.1.1 is used. | Add version |
| `cryptography` library | Not checked yet. | Open |
| v1 paper | Not published; cannot support the prototype claim (B9). | Reword |

There is no related-work section and only 8 references, which a reviewer will probably criticise.

## E. Status of the earlier lists

Confirmed fixed in the script: Table 5 waiting times; Table 4 delays; the 1.25 ratio; the queue model described as simulated; ground-truth wording; 16 of 30 detections; 10% sampling; the 25x cost ratio; run durations; ledger parameters.
Still open: A1, B3, B5, B6, B15, B16, C17, and the Fabric author list.

## F. Not finished

1. Cause of the 38.3 vs 85.5 s gap (B15).
2. Reason for the backend test failures. They do not affect the paper's results.
3. The `cryptography` reference.
4. Whether each reference supports its sentence: planned for step 3.

## G. Proposed reruns (30 fixed seeds, 0 to 29)

| Experiment | Why |
|---|---|
| S2 reputation sweep | A2, A3, B7 |
| S2-d threshold sweep | B6 |
| Sensitivity | A4, A5 |
| S3 | B4 |
| S1 and main S2 | No rerun needed; correct the text and figures. |

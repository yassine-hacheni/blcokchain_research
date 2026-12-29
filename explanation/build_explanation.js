const path = require("path"), fs = require("fs");
const D = require(path.join(__dirname, "../pdfx/node_modules/docx"));
const F = "Calibri", W = 9360, FIG = path.join(__dirname, "../Simulation/results/figures/");
const k = [];
const run = (t) => t.split("**").map((x, i) => new D.TextRun({ text: x, bold: i % 2 == 1 }));
const H = (t) => k.push(new D.Paragraph({ heading: D.HeadingLevel.HEADING_1, children: [new D.TextRun(t)] }));
const H2 = (t) => k.push(new D.Paragraph({ heading: D.HeadingLevel.HEADING_2, children: [new D.TextRun(t)] }));
const P = (t, o = {}) => k.push(new D.Paragraph({ children: run(t), ...o }));
const B = (...a) => a.forEach((t) => k.push(new D.Paragraph({ numbering: { reference: "b", level: 0 }, spacing: { after: 60 }, children: run(t) })));
let list = 0; const N = (...a) => { list++; a.forEach((t) => k.push(new D.Paragraph({ numbering: { reference: "n", level: 0, instance: list }, spacing: { after: 60 }, children: run(t) }))); };
const CODE = (...a) => a.forEach((t, i) => k.push(new D.Paragraph({ shading: { type: D.ShadingType.CLEAR, fill: "EEF3F2" }, spacing: { before: i ? 0 : 60, after: i == a.length - 1 ? 140 : 0 }, keepLines: true, keepNext: i < a.length - 1, children: [new D.TextRun({ text: t, font: "Consolas", size: 18 })] })));
const TB = (head, rows, w) => { const b = { style: D.BorderStyle.SINGLE, size: 4, color: "B9C7C5" };
  k.push(new D.Table({ width: { size: W, type: D.WidthType.DXA }, columnWidths: w, rows: [head, ...rows].map((r, i) => new D.TableRow({ tableHeader: i == 0, cantSplit: true, children: r.map((t, j) => new D.TableCell({ width: { size: w[j], type: D.WidthType.DXA }, borders: { top: b, bottom: b, left: b, right: b }, margins: { top: 60, bottom: 60, left: 110, right: 110 }, shading: i ? undefined : { type: D.ShadingType.CLEAR, fill: "DCE9E7" }, children: [new D.Paragraph({ spacing: { after: 0 }, children: i ? run(t) : [new D.TextRun({ text: t, bold: true })] })] })) })) }));
  k.push(new D.Paragraph({ spacing: { after: 80 }, children: [] })); };
const PIC = (f, alt, w) => { const d = fs.readFileSync(FIG + f + ".png"), iw = d.readUInt32BE(16), ih = d.readUInt32BE(20); k.push(new D.Paragraph({ alignment: D.AlignmentType.CENTER, keepNext: true, children: [new D.ImageRun({ type: "png", data: d, transformation: { width: w, height: Math.round(w * ih / iw) }, altText: { title: alt, description: alt, name: f } })] })); k.push(new D.Paragraph({ alignment: D.AlignmentType.CENTER, children: [new D.TextRun({ text: alt, italics: true, size: 19, color: "4A5B5C" })] })); };
const Q = (q, ...a) => { k.push(new D.Paragraph({ heading: D.HeadingLevel.HEADING_2, children: [new D.TextRun(q)] })); a.forEach((t) => P(t)); };

k.push(new D.Paragraph({ heading: D.HeadingLevel.TITLE, children: [new D.TextRun("The TrustChain-IoT simulation, explained simply")] }));
P("This document explains what the simulation does, how to run it, and how to answer questions about it. No blockchain knowledge is needed.");
P("**The most important point:** the ledger is simulated. No Hyperledger Fabric network was deployed or measured. The signatures, hashes and Merkle trees are real calculations.");

H("1. The idea in one minute");
P("Sensors send records. Later, somebody may change a stored record, or a sensor may be hacked. TrustChain-IoT deals with both problems:");
B("Each device **signs** its records, so the gateway knows who sent them.", "The gateway groups records and calculates one **fingerprint** for the group (the Merkle root).", "The fingerprint goes to a **ledger**, a shared notebook that is hard to rewrite. The records stay in normal storage.", "An **auditor** calculates the fingerprint again later. If it differs from the ledger, something was changed.", "A device that behaves badly is **revoked**: its new records are refused.");
P("The simulation measures how much this costs, how fast changes are found, and how fast hacked devices are cut off.");

H("2. The components");
PIC("fig_architecture", "What the simulator contains", 380);
TB(["Component", "What it does", "Real or modeled?", "Code"], [
 ["Devices (100)", "Create and sign records, about 50 per second in total", "Modeled devices, real Ed25519 signatures", "src/core/device.py"],
 ["Gateway", "Checks records, keeps a trust score per device, groups records, builds the tree", "Real checks; its speed is modeled as a queue", "src/core/gateway.py"],
 ["Merkle tree", "Turns a group of records into one root", "Real (SHA-256)", "src/core"],
 ["Ledger", "Stores roots and revocations after a random waiting time; can fail and retry", "**Modeled**", "src/core/ledger.py"],
 ["Off-chain store", "Keeps the records", "In memory", "src/core/offchain.py"],
 ["Auditor", "Recalculates roots and compares them with the ledger", "Real comparison", "src/scenarios"],
 ["Attack injector", "Changes records or makes devices misbehave at random times", "Modeled", "src/attacks/injector.py"]], [1500, 3500, 2360, 2000]);

H("3. How events flow");
P("The simulator is a **discrete-event** simulation. It has a virtual clock that jumps from one event to the next, so it does not wait in real time. One record travels like this:");
N("A device creates a record, signs it and sends it.", "The record waits in the gateway queue. If the queue is full, the device retries, and after too many tries the record is lost.", "The gateway checks the signature, the time, the counter and the policy, then updates the trust score of the device.", "An accepted record goes to storage and joins the open group.", "The group closes when it has B records or after T seconds. The gateway builds the tree and sends the signed root to the ledger.", "The ledger confirms after a random delay. If an attempt fails, it tries again, up to three more times.", "The auditor compares stored records with the ledger.", "At the end, a scoring step compares what the system found with the true attack times. The system itself never sees those times.");

H("4. The scenarios");
TB(["Scenario", "Question", "What changes"], [
 ["S1 batching", "How large should a group be?", "Group size B = 1, 10, 50, 100; waiting time T = 1, 5, 15, 30 s"],
 ["S1 audit", "How should the auditor work?", "Five audit methods"], ["S1 tampering", "Are all kinds of change found?", "Five kinds of change"],
 ["S1 load", "What happens with too much data?", "50 to 500 records per second for a gateway that can handle 150"],
 ["S2 revocation", "Which method cuts off a hacked device best?", "Trust score, check every 60 s, human operator; 30%, 15%, 5% bad events, or no attack"],
 ["S2 threshold and sweep", "How strict should the trust score be?", "Threshold from 0.3 to 0.9; other ways to calculate the score"],
 ["S2 profiles", "Does the kind of attack matter?", "Several devices, on and off, slowly growing, coordinated, very quiet"],
 ["S3 combined", "What happens to records still waiting when a device is cut off?", "Keep them, reject them, or keep and mark them"],
 ["Sensitivity", "What if the ledger is faster or slower?", "Fast, normal, slow and congested ledger"]], [1900, 3500, 3960]);
P("Every setting runs 30 times with seeds 0 to 29. A seed fixes the random numbers, so the same seed gives the same run again. Only CPU times change from run to run.");

H("5. The metrics");
TB(["Metric", "Meaning", "Good value"], [
 ["Detection delay", "Time from the first change to the audit that finds it", "Low"], ["Damage window W", "Time from the hack to the moment the device is cut off. Only exists if the device is cut off", "Low"],
 ["Malicious records accepted", "Bad records that got in before the cut-off, or before the end if there was none", "Low"], ["Detection rate", "Share of runs where at least one hacked device was cut off", "High"],
 ["False positives", "Healthy devices that were cut off by mistake", "Low"], ["Payload per record", "Bytes written to the ledger, divided by the number of records", "Low"],
 ["Commit latency", "Time from closing a group to the ledger confirming it", "Low"], ["Throughput and drops", "Records accepted per second, and share of records lost", "High; low"]], [2300, 5660, 1400]);
P("**Reading statistics.** A p-value below 0.05 means that the difference would be unusual if the two methods were really equal. When many comparisons are made, some look good by luck, so the p-values are corrected (Holm method). Cliff’s delta tells how large the difference is, from −1 to 1; 0 means no difference.");

H("6. The main results");
B("Groups of 100 cut the ledger payload from 133 to 1.3 bytes per record. The median detection delay rises from 0.76 to 2.10 s.", "All five kinds of change were found in all 30 runs, with median delays of 1.4 to 5.6 s.", "A gateway that handles 150 records per second loses 24% of the records at a nominal 200 per second, and 68% at 500.", "No revocation method always wins (see the table below).", "A slow ledger makes everything slower: with groups of 100, the median delay is 1.39 s on a fast ledger and 8.29 s on a congested one.");
TB(["Bad events", "Trust score: bad records accepted", "Check every 60 s: bad records accepted", "Better"], [["30%", "24.6", "32.5", "Trust score"], ["15%", "65.1", "31.6", "Check every 60 s"], ["5%", "147.9", "76.0", "Check every 60 s"]], [1500, 2900, 3160, 1800]);
P("These numbers use the default settings (α = 0.9, threshold 0.6). In these three tests, the trust score cut off no healthy device and the 60 s check cut off 1.1% of them.");
PIC("s2_roc", "Effect of the threshold with 15% bad events. A stricter score is faster, but at 0.9 it cuts off 58% of healthy devices.", 380);

H("7. How to run it");
P("You need Python 3 and a terminal opened in the folder **v3/Simulation**. Install the packages once and run the tests:");
CODE("python -m pip install -r requirements.txt", "python -m pytest -q");
P("Try a short run. The **--output** option matters: without it, the short run overwrites the full results of that experiment.");
CODE("python -m src.run --config configs/s1_batch_interval.yaml --quick --jobs 4 --output results/trial/s1.csv");
P("Run a full experiment (this replaces its result file):");
CODE("python -m src.run --config configs/s2_revocation.yaml --jobs 8");
P("Repeat the 1,680 runs that were redone for this version. If it is stopped, start it again and it continues. If all runs are already saved in results/_rerun, it has nothing left to do; use a copy of the project without that folder to start from zero. It took about half an hour with 8 parallel jobs on the computer used here.");
CODE("python analysis/rerun_affected.py --jobs 8");
P("Rebuild all summary tables, statistics and figures from the raw results:");
CODE("python analysis/analyze.py");
TB(["Folder", "Content"], [["configs/", "Settings of each experiment"], ["results/<experiment>/runs.csv", "Raw results, one line per run"], ["results/*_summary.csv and stats_summary.csv", "Tables and statistical tests"], ["results/figures/", "Figures of the paper"], ["tests/", "Automatic checks of the code"]], [4300, 5060]);

H("8. Questions and answers");
Q("1. Did you use a real blockchain?", "No. The ledger is a model that imitates waiting times and failures. Prototype code for Hyperledger Fabric exists in the project, but it was not run, and no result comes from it.");
Q("2. Then what is real in your work?", "The signatures (Ed25519), the hashes (SHA-256), the Merkle trees and the comparison made by the auditor. The program really calculates them.");
Q("3. Where do the ledger speeds come from?", "They are assumptions, chosen to cover a wide range: medians of 0.2, 0.8, 3 and 6 seconds. They are not measurements. This is why we repeated the batching and pending-record tests with all four speeds. The revocation tests were not repeated.");
Q("4. Why not just use a normal database with signatures?", "That may be enough when one trusted organization manages the data. A shared ledger is interesting when several parties do not fully trust each other. We did not compare the two, so we do not claim that blockchain is better.");
Q("5. What does the “no anchoring” baseline prove?", "Very little. Without fingerprints nothing can be detected, so its result is 0% by construction. It only checks that the scoring works.");
Q("6. Your detection rate is 100%. Is that not suspicious?", "It is expected. A changed record always gives a different hash, and the auditor checks all records. The useful result is the delay. When the auditor checks only 10% of the records each time, 3 of 30 attacks are missed.");
Q("7. What is the best group size?", "It depends on how fast you need the alarm. On a normal ledger, groups of 100 save 99% of the payload for about 1.3 s of extra delay. On a slow ledger, the group size has little clear effect on the delay.");
Q("8. Why is the trust score worse for quiet attacks?", "Each good record raises the score again. If bad records are rare, the score recovers before it reaches the limit. The 60 s check only adds up bad records, so it does not forget within that minute.");
Q("9. So is the trust score a failure?", "No. It was better when bad events were frequent, and it makes very few mistakes with healthy devices. In the test with noisier healthy devices it cut off 0.1% of them, against 14.2% for the 60 s check. It also got better at 15% bad events with a stricter threshold.");
Q("10. Why not simply use the threshold 0.8?", "At 15% bad events it looked good: W fell to 28.9 s, against 51.9 s for the 60 s check, and 0.5% of healthy devices were cut off. But we chose it after seeing these same runs. It must be tested on new seeds and other attacks first. At 0.9, 58% of healthy devices were cut off.");
Q("11. Why does the same method give 38 s in one test and 85 s in another?", "The two tests give a different weight to “burst” violations: 1.0 and 0.5. We changed one setting at a time. Changing only this weight moved the main result from 38.3 to 106.0 s, and the other result from 85.5 to 31.8 s. Timing and healthy-device noise had little effect.");
Q("12. In the 30% case, is the trust score really better?", "It accepts fewer bad records, and that difference is significant after correction (p = 0.045). Its damage window is also shorter on average (38.3 against 47.9 s), but that difference is not significant after correction (p = 0.063). We report both.");
Q("13. Are 30 repeats enough?", "They are enough to show large differences. Small differences stay uncertain, which is why we report corrected p-values and effect sizes. For quiet attacks, few devices are caught, so those damage windows rest on few runs.");
Q("14. What if the gateway itself is hacked?", "That is a weak point. A hacked gateway could change a record before building the tree. The auditor checks hashes only, so it would not notice. If the auditor also checked the device signatures, this change would be found, at a higher CPU cost.");
Q("15. What if a hacked sensor sends false but normal-looking values?", "The system does not catch it. It proves that a record was not changed, not that it is true. Catching false values would need other methods, such as comparing nearby sensors.");
Q("16. Can the system handle thousands of devices?", "We did not test that. We used 100 devices and one gateway. The limit of 150 records per second in the load test is a setting, not a measured speed. More devices would need more gateways, which are not modeled.");
Q("17. What happens to the ledger record if the ledger keeps failing?", "After four failed attempts the group has no fingerprint in the ledger, so it cannot be proved later. On the congested ledger this happened to about 0.05% of the groups. A real system should store these groups and send them again.");
Q("18. What did you correct in this version?", "Some devices cut off before the hack were wrongly counted as successes. The sliding-window score could cut off a device after a single early mistake. Ledger retries were always reported as zero, and the ledger tests used failure rates different from those in the text. We fixed the code, repeated the affected experiments, and now report every attack condition, including those where the trust score loses.");
Q("19. How can someone check your results?", "All settings, seeds, raw results and scripts are in the project. As a check, we repeated 83 runs of the original code with one seed, and they gave the same results, except for CPU times. The tables and figures are built from the raw files.");
Q("20. What is the next step?", "Run the same experiments on a real Fabric network, compare them with a normal secure database, and test a combination of the trust score and the 60 s check on new seeds.");

const h = (size, before, after) => ({ run: { font: F, size, bold: true, color: "0F4C4A" }, paragraph: { spacing: { before, after }, keepNext: true } });
const doc = new D.Document({ title: "The TrustChain-IoT simulation, explained simply", creator: "", styles: { default: { document: { run: { font: F, size: 22 }, paragraph: { spacing: { after: 120, line: 269 } } }, title: h(44, 0, 160), heading1: h(30, 320, 120), heading2: h(23, 180, 60) } },
  numbering: { config: [{ reference: "b", levels: [{ level: 0, format: D.LevelFormat.BULLET, text: "•", alignment: D.AlignmentType.LEFT, style: { paragraph: { indent: { left: 500, hanging: 260 } } } }] }, { reference: "n", levels: [{ level: 0, format: D.LevelFormat.DECIMAL, text: "%1.", alignment: D.AlignmentType.LEFT, style: { paragraph: { indent: { left: 500, hanging: 360 } } } }] }] },
  sections: [{ properties: { page: { size: { width: 11906, height: 16838 }, margin: { top: 1273, bottom: 1273, left: 1273, right: 1273 } } }, footers: { default: new D.Footer({ children: [new D.Paragraph({ alignment: D.AlignmentType.RIGHT, children: [new D.TextRun({ children: [D.PageNumber.CURRENT], size: 18 })] })] }) }, children: k }] });
D.Packer.toBuffer(doc).then((b) => { fs.writeFileSync(path.join(__dirname, "../TrustChain_Simulation_Explained.docx"), b); console.log("explanation ok"); });

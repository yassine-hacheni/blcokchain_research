const pptxgen = require("pptxgenjs");
const { applyTheme } = require(process.argv[2]);
const OUT = process.argv[3];
const THEME = { name: "TrustChain", headFontFace: "Cambria", bodyFontFace: "Calibri",
  colors: { dk1: "1B2B2E", lt1: "FFFFFF", dk2: "0F4C4A", lt2: "E8F2F0", accent1: "14807A", accent2: "E2682A", accent3: "8FA7A5", accent4: "C9DEDA", accent5: "5B6F70", accent6: "B23A2E", hlink: "14807A", folHlink: "5B6F70" } };
const p = new pptxgen(); p.layout = "LAYOUT_WIDE"; p.theme = { headFontFace: THEME.headFontFace, bodyFontFace: THEME.bodyFontFace };
p.title = "TrustChain-IoT: can we trust what sensors tell us?";
const C = p.SchemeColor, dk = C.text2, ink = C.text1, soft = C.background2, white = C.background1, a = C.accent1, o = C.accent2, mut = C.accent5;
const title = (color) => ({ placeholder: { options: { name: "title", type: "title", x: 0.7, y: 0.45, w: 11.9, h: 0.95, fontSize: 36, bold: true, color, align: "left", valign: "middle", margin: 0 }, text: "" } });
p.defineSlideMaster({ title: "Content", background: { color: white }, objects: [title(dk)], slideNumber: { x: 12.2, y: 6.95, w: 0.6, h: 0.3, fontSize: 11, color: mut, align: "right" } });
p.defineSlideMaster({ title: "Dark", background: { color: dk }, objects: [
  { placeholder: { options: { name: "title", type: "title", x: 0.7, y: 0.7, w: 7.6, h: 2.6, fontSize: 44, bold: true, color: white, align: "left", valign: "bottom", margin: 0 }, text: "" } },
  { placeholder: { options: { name: "body", type: "body", x: 0.7, y: 3.55, w: 7.0, h: 1.5, fontSize: 20, color: C.accent4, align: "left", valign: "top", margin: 0 }, text: "" } }] });
let n = 0;
const T = (s, t, x, y, w, h, k = {}) => s.addText(t, { isTextBox: true, x, y, w, h, fontSize: 16, color: ink, margin: 0, valign: "top", objectName: "Text " + ++n, ...k });
const B = (s, t, x, y, w, h, k = {}) => s.addText(t, { shape: p.ShapeType.roundRect, rectRadius: 0.1, x, y, w, h, fontSize: 18, bold: true, align: "center", valign: "middle", color: white, fill: { color: a }, objectName: "Box " + ++n, ...k });
const L = (s, x1, y1, x2, y2, k = {}) => s.addShape(p.ShapeType.line, { x: Math.min(x1, x2), y: Math.min(y1, y2), w: Math.abs(x2 - x1), h: Math.abs(y2 - y1), flipH: x2 < x1, flipV: y2 < y1, line: { color: mut, width: 2, endArrowType: "triangle", ...k }, objectName: "Arrow " + ++n });
const S = (t, sec, m = "Content") => { const s = p.addSlide({ masterName: m, sectionTitle: sec }); s.addText(t, { placeholder: "title" }); return s; };
const ch = () => ({ showTitle: true, titleFontFace: "+mn-lt", titleFontSize: 16, titleColor: ink, showValue: true, dataLabelFontFace: "+mn-lt", dataLabelFontSize: 14, dataLabelColor: ink, dataLabelPosition: "outEnd",
  catAxisLabelFontFace: "+mn-lt", catAxisLabelFontSize: 14, catAxisLabelColor: ink, valAxisHidden: true, valGridLine: { style: "none" }, catGridLine: { style: "none" }, showLegend: false, barGapWidthPct: 60 });

p.addSection({ title: "Problem and idea" });
let s = S("Can we trust what sensors tell us?", "Problem and idea", "Dark");
s.addText("TrustChain-IoT: testing a blockchain-based protection for connected devices, by simulation", { placeholder: "body" });
["", "", ""].forEach((_, i) => { B(s, "", 9.2, 1.4 + i * 1.65, 2.6, 1.15, { fill: { color: i == 1 ? o : a }, objectName: "Block " + i }); if (i < 2) L(s, 10.5, 2.55 + i * 1.65, 10.5, 3.05 + i * 1.65, { color: C.accent4 }); });
["Record", "Fingerprint", "Shared notebook"].forEach((t, i) => T(s, t, 9.2, 1.4 + i * 1.65, 2.6, 1.15, { align: "center", valign: "middle", color: white, bold: true, fontSize: 18 }));
s.addNotes(`Hello everyone. Think about a fridge that stores vaccines. A small sensor inside sends the temperature every few seconds. One day somebody asks: was the fridge always cold enough? We open the records and read the answer. But how do we know that nobody changed those records?

That is the question behind this project, called TrustChain-IoT. IoT means Internet of Things: everyday objects that send data over a network.

Our work tests a way to protect that data using ideas from blockchain. One thing must be clear from the start: we tested it by simulation. We did not install a real blockchain. I will explain what that means, what we found, and where the limits are.`);

s = S("Two things can go wrong", "Problem and idea");
[["1", "Someone changes a record", "The data was correct when it was sent. Later, someone edits it in storage.", "How fast do we notice?"], ["2", "A device is hacked", "The device still looks normal, but it now sends bad records.", "How fast can we cut it off?"]].forEach((r, i) => {
  const x = 0.7 + i * 6.1; s.addShape(p.ShapeType.roundRect, { x, y: 1.8, w: 5.8, h: 4.5, rectRadius: 0.1, fill: { color: soft }, objectName: "Card " + i });
  s.addText(r[0], { shape: p.ShapeType.ellipse, x: x + 0.4, y: 2.15, w: 0.8, h: 0.8, align: "center", valign: "middle", fontSize: 24, bold: true, color: white, fill: { color: i ? o : a }, margin: 0, objectName: "Number " + i });
  T(s, r[1], x + 1.4, 2.15, 4.1, 0.8, { fontSize: 24, bold: true, valign: "middle" }); T(s, r[2], x + 0.4, 3.35, 5.0, 1.2, { fontSize: 20 }); T(s, r[3], x + 0.4, 5.0, 5.0, 0.8, { fontSize: 22, bold: true, color: i ? C.accent6 : a }); });
s.addNotes(`Two things can go wrong.

First, somebody can change a record after it was sent. The sensor was honest, but the stored value is edited later. For example, a warm fridge suddenly looks cold in the files.

Second, the device itself can be hacked. It is still a known device, with a valid identity, but now it sends bad records.

These two problems need two different answers. For the first one, we want to notice the change quickly. For the second one, we want to cut the device off quickly. Cutting off a device is called revocation: the system stops accepting its data.

So, please remember two questions for the rest of this talk. How fast do we notice a change? And how fast can we cut off a hacked device?`);

s = S("The idea: keep a fingerprint, not the data", "Problem and idea");
[["Sign", "The sensor signs each record"], ["Check", "A gateway checks it"], ["Group", "Many records become one fingerprint"], ["Store", "The fingerprint goes into a shared ledger"], ["Compare", "An auditor recomputes it later"]].forEach((r, i) => {
  const x = 0.7 + i * 2.42; B(s, r[0], x, 2.2, 1.95, 1.0, { fontSize: 20, fill: { color: i == 3 ? o : a } }); if (i < 4) L(s, x + 1.98, 2.7, x + 2.39, 2.7); T(s, r[1], x, 3.4, 1.95, 1.4, { fontSize: 16, align: "center" }); });
s.addShape(p.ShapeType.roundRect, { x: 0.7, y: 5.2, w: 11.65, h: 1.2, rectRadius: 0.1, fill: { color: soft }, objectName: "Summary card" });
T(s, "If one record changes, the fingerprint no longer matches.", 1.0, 5.2, 11.0, 1.2, { fontSize: 24, bold: true, color: dk, valign: "middle" });
s.addNotes(`Here is the idea, in five steps.

The sensor signs each record. A digital signature works like a personal seal: it shows who sent the record. Then a gateway, which is a small computer between the sensors and the rest of the system, checks that seal.

The gateway puts many records together and calculates one short fingerprint for the whole group. Only this fingerprint goes into the ledger. A ledger is like a shared notebook where pages can be added, but not quietly rewritten. The records themselves stay in normal storage.

Later, an auditor takes the stored records, calculates the fingerprint again, and compares it with the notebook. If even one record was changed, the two fingerprints will not match. So the ledger does not hold the data. It holds the evidence.`);

p.addSection({ title: "How it works" });
s = S("One changed record changes the top", "How it works");
const lv = [[1.0, 2.9, 4.8, 6.7], [1.95, 5.75], [3.85]], ys = [5.35, 3.75, 2.15], lab = [["Record 1", "Record 2", "Record 3", "Record 4"], ["Hash", "Hash"], ["Root"]];
for (let l = 0; l < 2; l++) lv[l].forEach((x, i) => L(s, x + 0.8, ys[l], lv[l + 1][i >> 1] + 0.8, ys[l + 1] + 0.8));
lv.forEach((r, l) => r.forEach((x, i) => { const bad = [2, 1, 0][l] === i; B(s, lab[l][i], x, ys[l], 1.6, 0.8, { fontSize: 16, fill: { color: bad ? o : a } }); }));
T(s, [{ text: "Orange: what changes when record 3 is edited", options: { bold: true, color: C.accent6, breakLine: true } }, { text: "Every step above it changes too, up to the root.", options: {} }], 9.0, 2.15, 3.6, 1.7, { fontSize: 20 });
T(s, [{ text: "Only the root goes to the ledger", options: { bold: true, color: dk, breakLine: true } }, { text: "One short value stands for the whole group.", options: {} }], 9.0, 4.35, 3.6, 1.7, { fontSize: 20 });
s.addNotes(`This group fingerprint is called a Merkle tree. The name is not important. The picture is.

At the bottom we have four records. Each record gets its own fingerprint, called a hash. Then we combine the fingerprints two by two, until only one is left at the top. That last one is called the root.

Now imagine that someone edits record three. Its fingerprint changes. So the one above it changes, and then the root changes as well. You can follow the orange path.

This is why the ledger only needs one short value for the whole group. In our tests, a group has up to one hundred records. It saves a lot of space, and a change in any single record still shows.`);

s = S("We tested it in a simulator", "How it works");
[["Real", a, ["Digital signatures", "Fingerprints and trees", "The checks by the auditor"]], ["Modeled", o, ["The blockchain ledger", "The gateway's speed", "The devices and the attacks"]]].forEach((r, i) => {
  const x = 0.7 + i * 4.05; s.addShape(p.ShapeType.roundRect, { x, y: 1.8, w: 3.8, h: 4.5, rectRadius: 0.1, fill: { color: soft }, objectName: "Card " + r[0] });
  B(s, r[0], x + 0.35, 2.15, 3.1, 0.75, { fontSize: 22, fill: { color: r[1] } }); T(s, r[2].map((t, j) => ({ text: t, options: { bullet: true, breakLine: j < 2, paraSpaceAfter: 12 } })), x + 0.35, 3.25, 3.2, 2.7, { fontSize: 20 }); });
[["100", "simulated devices"], ["50", "records per second"], ["30", "repeats of every test"]].forEach((r, i) => { T(s, r[0], 9.1, 1.75 + i * 1.6, 3.4, 0.85, { fontSize: 54, bold: true, color: a, fontFace: "+mj-lt", valign: "middle" }); T(s, r[1], 9.1, 2.65 + i * 1.6, 3.4, 0.4, { fontSize: 18, color: mut }); });
s.addNotes(`How did we test this? With a simulator, a program that imitates the system. It is a bit like a flight simulator: some parts are exactly like the real thing, and others are a model.

The signatures and the fingerprints are real. The program really calculates them. The ledger is a model. The program only imitates how long a ledger takes to save something, and how often it fails. No real blockchain was running.

Our virtual world has one hundred devices, which together send about fifty records per second. We then launch attacks at random moments. We repeat every test thirty times with different random numbers, so one lucky or unlucky run does not decide the result. The random numbers are fixed, so anyone can repeat the same tests.`);

p.addSection({ title: "Results" });
s = S("Grouping records saves 99% of the space", "Results");
s.addChart(p.charts.BAR, [{ name: "Bytes per record", labels: ["No grouping", "Groups of 100"], values: [133, 1.33] }], { ...ch(), x: 0.7, y: 1.7, w: 5.7, h: 3.7, title: "Ledger data per record (bytes)", valAxisMinVal: 0, valAxisMaxVal: 155, chartColors: [THEME.colors.accent1], dataLabelFormatCode: "0.0", altText: "Bar chart: 133 bytes per record without grouping, 1.3 with groups of 100" });
s.addChart(p.charts.BAR, [{ name: "Seconds", labels: ["No grouping", "Groups of 100"], values: [0.76, 2.10] }], { ...ch(), x: 6.7, y: 1.7, w: 5.7, h: 3.7, title: "Typical time to notice a change (seconds)", valAxisMinVal: 0, valAxisMaxVal: 2.5, chartColors: [THEME.colors.accent2], dataLabelFormatCode: "0.0", altText: "Bar chart: 0.8 seconds without grouping, 2.1 with groups of 100" });
T(s, "The price is about 1.3 extra seconds before a change is noticed.", 0.7, 5.75, 11.7, 0.7, { fontSize: 24, bold: true, color: dk, valign: "middle" });
s.addNotes(`First result: grouping records saves a lot of space.

Look at the left side. If every record is written to the ledger alone, each one needs 133 bytes. In groups of one hundred, it needs only about 1.3 bytes per record. That is one hundred times less.

But nothing is free. On the right, you see the typical time to notice a change. A record must wait until its group is full, so this time goes from 0.8 seconds to 2.1 seconds.

For a vaccine fridge, waiting about one second more is probably fine. For a machine that must stop immediately, it may not be. One detail: a real blockchain would add some extra data of its own, so the real sizes would be larger than these.`);

s = S("Every test change was found, but speed varies", "Results");
s.addChart(p.charts.BAR, [{ name: "Seconds", labels: ["Before saving", "One field", "After saving", "Many records", "Repeated"], values: [1.38, 1.49, 5.26, 5.26, 5.646] }], { ...ch(), x: 0.7, y: 1.7, w: 6.3, h: 3.7, title: "Time to notice, by type of change (seconds)", valAxisMinVal: 0, valAxisMaxVal: 6.6, catAxisLabelFontSize: 12, chartColors: [THEME.colors.accent1], dataLabelFormatCode: "0.0", altText: "Bar chart of median delay for five tamper types, from 1.4 to about 5.6 seconds" });
s.addChart(p.charts.BAR, [{ name: "Seconds", labels: ["Fast", "Normal", "Slow", "Congested"], values: [1.39, 2.10, 4.48, 8.29] }], { ...ch(), x: 7.2, y: 1.7, w: 5.3, h: 3.7, title: "By ledger speed, groups of 100 (seconds)", valAxisMinVal: 0, valAxisMaxVal: 9.6, catAxisLabelFontSize: 12, chartColors: [THEME.colors.accent2], dataLabelFormatCode: "0.0", altText: "Bar chart of median delay with groups of 100: 1.4 fast, 2.1 normal, 4.5 slow, 8.3 congested" });
T(s, "All five types of change were found in all 30 runs.", 0.7, 5.75, 11.7, 0.7, { fontSize: 24, bold: true, color: dk, valign: "middle" });
s.addNotes(`Second result: did the auditor find the changes? Yes. We tried five types of change, and all five were found in all thirty runs.

The left chart shows how long it took. Changes made before the group was saved in the ledger were found in about one and a half seconds. Changes made later took about five to six seconds, because the auditor checks everything again only once every ten seconds.

The right chart shows something important. When the ledger is slow, everything is slower. With a busy, congested ledger, the typical time is about eight seconds.

So the speed of the ledger matters a lot, and in our work that speed is an assumption, not a measurement. This is the main reason why a test on a real blockchain is still needed.`);

s = S("No single way to cut off a hacked device wins", "Results");
s.addChart(p.charts.BAR, [{ name: "Trust score", labels: ["Loud attack (30%)", "Medium (15%)", "Quiet attack (5%)"], values: [24.6, 65.1, 147.9] }, { name: "Check every 60 s", labels: ["Loud attack (30%)", "Medium (15%)", "Quiet attack (5%)"], values: [32.5, 31.6, 76.0] }], { ...ch(), x: 0.7, y: 1.7, w: 7.4, h: 4.6, title: "Bad records accepted per attack (fewer is better)", chartColors: [a, o], dataLabelFormatCode: "0", showLegend: true, legendPos: "b", legendFontFace: "+mn-lt", legendFontSize: 14, legendColor: ink, altText: "Bar chart. Trust score 25, 65, 148 bad records; 60 second check 33, 32, 76, for violation rates of 30, 15 and 5 percent" });
[["Trust score", "Best for loud attacks. Cut off no healthy device in these tests.", a], ["Check every 60 s", "Better for medium and quiet attacks. Cut off about 1% of healthy devices.", o]].forEach((r, i) => { s.addShape(p.ShapeType.roundRect, { x: 8.5, y: 1.8 + i * 2.3, w: 4.0, h: 2.05, rectRadius: 0.1, fill: { color: soft }, objectName: "Card " + r[0] }); s.addShape(p.ShapeType.ellipse, { x: 8.8, y: 2.12 + i * 2.3, w: 0.26, h: 0.26, fill: { color: r[2] }, objectName: "Key " + r[0] }); T(s, r[0], 9.2, 2.0 + i * 2.3, 3.1, 0.5, { fontSize: 20, bold: true, valign: "middle" }); T(s, r[1], 8.8, 2.6 + i * 2.3, 3.45, 1.15, { fontSize: 16 }); });
s.addNotes(`Third result: cutting off a hacked device. This is the most surprising one.

We compared two automatic methods. The first is a trust score. Every bad record lowers the score of a device, and every good record raises it again. If the score gets too low, the device is cut off. The second method is simpler. Every sixty seconds, we count the bad records.

The bars show how many bad records got through. Fewer is better. When the attack is loud, with many bad records, the trust score wins. When the attack is quieter, the simple count wins. Why? Because the good records in between repair the score, so the system forgets.

But the trust score has one big advantage. In these tests, it never cut off a healthy device. Making the score stricter helps, but if it is too strict, it cuts off more than half of the healthy devices.`);

p.addSection({ title: "Limits and close" });
s = S("What this study cannot tell us", "Limits and close");
[["No real blockchain", "Ledger speed and failures are assumptions."], ["One gateway", "A real system would need several."], ["No comparison with a normal secure database", "We cannot say that blockchain is the better choice."], ["Believable lies are not caught", "A hacked device can send false values that look normal."]].forEach((r, i) => { const x = 0.7 + (i % 2) * 6.1, y = 1.8 + (i >> 1) * 2.4; s.addShape(p.ShapeType.roundRect, { x, y, w: 5.8, h: 2.1, rectRadius: 0.1, fill: { color: soft }, objectName: "Card limit " + i }); T(s, r[0], x + 0.35, y + 0.2, 5.1, 0.8, { fontSize: 20, bold: true, color: C.accent6, valign: "middle" }); T(s, r[1], x + 0.35, y + 1.05, 5.1, 0.85, { fontSize: 18 }); });
s.addNotes(`Now the limits. They are important.

First, there was no real blockchain. The speed and the failures of the ledger are our assumptions.

Second, we used only one gateway. A real system would need several, and they would have to work together.

Third, we did not compare our design with a normal secure database. So we cannot say that blockchain is the better choice. We can only say how this design behaves.

Fourth, the system checks that a record was not changed. It does not check that the record is true. If a hacked sensor reports four degrees when it is really ten, and everything else looks normal, our system will not notice.`);

s = S("What to remember", "Limits and close", "Dark");
s.addText("Tested by simulation. The next step is a real blockchain network.", { placeholder: "body" });
[["100×", "less ledger data when records are grouped"], ["5 of 5", "types of change were found"], ["No winner", "the best way to cut off a device depends on the attack"]].forEach((r, i) => { T(s, r[0], 8.7, 0.9 + i * 1.95, 4.1, 0.85, { fontSize: 44, bold: true, color: white, fontFace: "+mj-lt", valign: "middle" }); T(s, r[1], 8.7, 1.78 + i * 1.95, 4.0, 0.75, { fontSize: 18, color: C.accent4 }); });
s.addNotes(`To finish, three things to remember.

One: grouping records makes the ledger data one hundred times smaller, for a small delay.

Two: every type of change that we tested was found, within seconds on a normal ledger.

Three: there is no perfect way to cut off a hacked device. The best method depends on the attack, and combining both methods is a good idea to test next.

All of this comes from a simulation. The next step is to repeat the tests on a real blockchain. Thank you for listening. I am happy to take your questions.`);

(async () => { await p.writeFile({ fileName: OUT }); await applyTheme(OUT, THEME); console.log("ok"); })();

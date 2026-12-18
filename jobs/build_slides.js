// Presentation generator (pptxgenjs), run ON THE EC2 WORKER by jobs/build_slides.py.
// Usage: node build_slides.js slides_data.json out.pptx
const fs = require("fs");
const path = require("path");
const pptxgen = require("pptxgenjs");
// Optional helper that writes the theme colours into the .pptx (not part of the public repository).
let applyTheme = async () => console.log("[slides] theme helper not found - keeping the pptxgenjs theme");
try {
  ({ applyTheme } = require(path.join(__dirname, "..", "tools", "pptx", "apply_theme.js")));
} catch (e) { /* keep the fallback */ }

const D = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
const OUT = process.argv[3];

const THEME = {
  name: "Semantic Cache on AWS",
  headFontFace: "Cambria",
  bodyFontFace: "Calibri",
  colors: {
    dk1: "1C2430", lt1: "FFFFFF", dk2: "0F2A43", lt2: "EDF3F8",
    accent1: "0E7C86", accent2: "F2A541", accent3: "3FA7D6",
    accent4: "7D8B99", accent5: "6C5B7B", accent6: "D1495B",
    hlink: "0E7C86", folHlink: "6C5B7B",
  },
};
const HEX = THEME.colors;
const pres = new pptxgen();
pres.layout = "LAYOUT_WIDE"; // 13.333 x 7.5 in
pres.author = D.meta.team.map((m) => m.name).join(", ");
pres.title = D.meta.title;
pres.subject = D.meta.course;
pres.theme = { headFontFace: THEME.headFontFace, bodyFontFace: THEME.bodyFontFace };
const C = pres.SchemeColor;

const pct = (x, d = 1) => `${(x * 100).toFixed(d)}%`;
const usd = (x) => `$${x.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
const ms = (x) => `${Math.round(x).toLocaleString("en-US")} ms`;
const W = 13.333;

// ---- layouts ---------------------------------------------------------------------------------
pres.defineSlideMaster({
  title: "DARK_TITLE",
  background: { color: C.text2 },
  objects: [
    { placeholder: { options: { name: "title", type: "title", x: 0.8, y: 1.9, w: 11.7, h: 1.9, fontSize: 40, bold: true,
        color: C.background1, valign: "bottom", margin: 0 }, text: "" } },
    { placeholder: { options: { name: "body", type: "body", x: 0.8, y: 4.05, w: 11.7, h: 2.4, fontSize: 18,
        color: C.background2, valign: "top", margin: 0 }, text: "" } },
  ],
});
pres.defineSlideMaster({
  title: "CONTENT",
  background: { color: C.background1 },
  margin: [0.5, 0.6, 0.6, 0.6],
  objects: [
    { placeholder: { options: { name: "title", type: "title", x: 0.6, y: 0.35, w: 12.1, h: 0.95, fontSize: 36, bold: true,
        color: C.text2, valign: "middle", margin: 0 }, text: "" } },
    { text: { text: "CS489 · Semantic caching on Amazon Web Services", options: { x: 0.6, y: 7.0, w: 7, h: 0.3,
        fontSize: 10, color: C.accent4, margin: 0 } } },
  ],
  slideNumber: { x: 12.2, y: 7.0, w: 0.5, h: 0.3, fontSize: 10, color: C.accent4 },
});

function content(section, title) {
  const s = pres.addSlide({ masterName: "CONTENT", sectionTitle: section });
  s.addText(title, { placeholder: "title" });
  return s;
}
function card(s, x, y, w, h, name) {
  s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x, y, w, h, rectRadius: 0.12, fill: { color: C.background2 },
    line: { color: C.background2 }, objectName: name });
}
function stat(s, x, y, w, value, label, name, color, size = 40) {
  card(s, x, y, w, 1.75, name);
  s.addText(value, { x: x + 0.25, y: y + 0.15, w: w - 0.5, h: 0.95, fontSize: size, bold: true, color: color || C.accent1,
    fontFace: "+mj-lt", margin: 0, isTextBox: true, objectName: name + "-value" });
  s.addText(label, { x: x + 0.25, y: y + 1.08, w: w - 0.5, h: 0.6, fontSize: 14, color: C.text1, margin: 0,
    valign: "top", isTextBox: true, objectName: name + "-label" });
}
function bullets(s, items, x, y, w, h, size = 18, name = "bullets") {
  s.addText(items.map((t, i) => ({ text: t, options: { bullet: true, breakLine: i < items.length - 1, paraSpaceAfter: 8 } })),
    { x, y, w, h, fontSize: size, color: C.text1, valign: "top", isTextBox: true, objectName: name });
}
const axisFont = { catAxisLabelFontFace: "+mn-lt", valAxisLabelFontFace: "+mn-lt", dataLabelFontFace: "+mn-lt",
  titleFontFace: "+mn-lt", legendFontFace: "+mn-lt" };
function chartBase(extra) {
  return Object.assign({
    catAxisLabelColor: "555555", valAxisLabelColor: "555555", catAxisLabelFontSize: 11, valAxisLabelFontSize: 11,
    valGridLine: { color: "E3E8EE", size: 0.75 }, catGridLine: { style: "none" },
    showTitle: true, titleFontSize: 14, titleColor: HEX.dk2, dataLabelColor: "333333", dataLabelFontSize: 11,
  }, axisFont, extra);
}

const m = Object.fromEntries(D.methods.map((x) => [x.name, x]));
const P = m["Proposed"], G = m["GPTCache-style τ=0.70"], X = m["Exact match"];
const L = D.latency;

// ---- 1 title ----------------------------------------------------------------------------------
pres.addSection({ title: "Introduction" });
let s = pres.addSlide({ masterName: "DARK_TITLE", sectionTitle: "Introduction" });
s.addText(D.meta.title, { placeholder: "title" });
s.addText([
  { text: `${D.meta.course} · ${D.meta.phase}`, options: { breakLine: true } },
  { text: D.meta.team.map((t) => `${t.name} (${t.id})`).join("   ·   "), options: { breakLine: true } },
  { text: `Built and run on Amazon Web Services · ${D.aws.region} · run ${D.run_id}` },
], { placeholder: "body" });
s.addNotes("Introduce the team and the question: how much LLM cost and latency can a semantic cache remove, and how do we keep it from returning wrong answers? Everything shown today ran on AWS.");

// ---- 2 problem --------------------------------------------------------------------------------
s = content("Introduction", "Every LLM call costs money and seconds");
stat(s, 0.6, 1.6, 3.9, usd(D.no_cache_cost), `per 100,000 requests to ${D.llm} without a cache (measured tokens)`, "stat-cost");
stat(s, 4.75, 1.6, 3.9, ms(L.no_cache_llm.p50), `median latency of one ${D.llm} call, measured from our EC2 worker`, "stat-latency");
stat(s, 8.9, 1.6, 3.85, "31%", "of ChatGPT queries resemble an earlier one (MeanCache, IPDPS 2025)", "stat-repeat", C.accent2);
bullets(s, [
  `An exact-match cache misses paraphrases: only ${pct(X.hit)} hits on our test requests.`,
  "A semantic cache reuses answers for questions that mean the same thing — but a wrong match returns a wrong answer.",
  "Goal: maximise reuse while keeping wrong answers inside an explicit budget, fully on the cloud.",
], 0.6, 3.75, 12.1, 2.9, 18, "problem-bullets");
s.addNotes("Numbers on this slide are measured, not quoted: cost uses the real token counts from Amazon Bedrock and the published on-demand price; latency is the median of our no-cache calls.");

// ---- 3 approach -------------------------------------------------------------------------------
s = content("Introduction", "How the semantic cache answers a prompt");
const steps = ["Prompt arrives at the gateway", "Embed with fine-tuned MiniLM", "FAISS: nearest cached prompt",
  `Similarity ≥ τ* (${D.tau.minilm_ft.toFixed(2)})?`, "Hit: return cached answer · Miss: call Amazon Bedrock, then cache"];
const bw = 2.25, gap = 0.2, y0 = 1.75;
steps.forEach((t, i) => {
  const x = 0.6 + i * (bw + gap);
  card(s, x, y0, bw, 1.9, `step-${i + 1}`);
  s.addShape(pres.shapes.OVAL, { x: x + 0.2, y: y0 + 0.2, w: 0.5, h: 0.5, fill: { color: i === 3 ? C.accent2 : C.accent1 },
    line: { color: i === 3 ? C.accent2 : C.accent1 }, objectName: `step-dot-${i + 1}` });
  s.addText(String(i + 1), { x: x + 0.2, y: y0 + 0.2, w: 0.5, h: 0.5, fontSize: 16, bold: true, align: "center",
    valign: "middle", color: C.background1, margin: 0, isTextBox: true, objectName: `step-num-${i + 1}` });
  s.addText(t, { x: x + 0.2, y: y0 + 0.8, w: bw - 0.4, h: 1.0, fontSize: 14, color: C.text1, valign: "top", margin: 0,
    isTextBox: true, objectName: `step-text-${i + 1}` });
});
s.addText("Our two improvements over a GPTCache-style cache", { x: 0.6, y: 4.0, w: 12.1, h: 0.5, fontSize: 20, bold: true,
  color: C.text2, margin: 0, isTextBox: true, objectName: "improve-head" });
bullets(s, [
  `Embedding model fine-tuned on Amazon EC2 with ${D.finetune.train_pairs.toLocaleString("en-US")} Quora pairs (contrastive loss, 1 epoch).`,
  `Error-budgeted threshold τ*: the lowest τ whose wrong-answer rate on held-out tune data is ≤ ${pct(D.eps, 0)} — instead of the 0.70 default.`,
  "Bounded memory: LRU, LFU and FIFO eviction compared on a 50,000-request workload.",
], 0.6, 4.55, 12.1, 2.3, 17, "improve-bullets");

// ---- 4 architecture ---------------------------------------------------------------------------
pres.addSection({ title: "Cloud implementation" });
s = content("Cloud implementation", "Everything runs on AWS: one VPC, two AZs");
s.addImage({ path: path.join(D.figures, D.arch_png), x: 1.35, y: 1.4, w: 10.6, h: 5.45,
  sizing: { type: "contain", w: 10.6, h: 5.45 }, altText: "AWS architecture and data flow", objectName: "architecture" });
s.addNotes(`One CloudFormation stack in ${D.aws.region}: VPC 10.0.0.0/16 with a public and a private subnet in each of two Availability Zones, Internet gateway, NAT gateway, S3 gateway endpoint. The ALB is in the public subnets; the EC2 worker, the Auto Scaling group and the Fargate task are in private subnets. S3 bucket ${D.bucket} (Block Public Access, versioning). The LLM is Amazon Bedrock ${D.llm}. IAM roles on every instance, task and Lambda; no access keys; no SSH (Systems Manager).`);

// ---- 4b scaling + monitoring ------------------------------------------------------------------
s = content("Cloud implementation", "Scales out under load, monitored in CloudWatch");
s.addImage({ path: path.join(D.figures, "fig10_autoscaling.png"), x: 0.6, y: 1.45, w: 7.9, h: 4.45,
  sizing: { type: "contain", w: 7.9, h: 4.45 }, altText: "Auto Scaling group under load", objectName: "autoscaling" });
bullets(s, [
  `Auto Scaling group ${D.load.instances_start} → ${D.load.max_in_service} instances across ${D.load.azs.join(" and ")} (target CPU ${D.cpu_target}%).`,
  `${D.load.throughput_rps.toFixed(0)} requests/s through the ALB, p50 ${D.load.p50.toFixed(0)} ms.`,
  "CloudWatch: dashboard, logs of every request, 3 alarms; Lambda stops the idle worker.",
  "Same gateway also runs as a Docker image (ECR) on ECS Fargate and on Kubernetes (Amazon EKS).",
], 8.75, 1.5, 4.0, 5.3, 15, "scaling-bullets");
s.addNotes("Load test: concurrent clients without cookies send cache-hit requests through the ALB; CPU rises above the target-tracking target and the group launches new instances in both Availability Zones. Show the CloudWatch dashboard during the demo.");

// ---- 4c Docker + Kubernetes -----------------------------------------------------------------------
if (D.eks) {
  const K = D.eks;
  s = content("Cloud implementation", "Docker image on Kubernetes: Amazon EKS");
  s.addImage({ path: path.join(D.figures, "fig11_eks_hpa.png"), x: 0.6, y: 1.5, w: 12.1, h: 3.45,
    sizing: { type: "contain", w: 12.1, h: 3.45 }, altText: "Kubernetes HorizontalPodAutoscaler on Amazon EKS", objectName: "eks-hpa" });
  bullets(s, [
    `One Dockerfile → image built on EC2 → Amazon ECR → runs on ECS Fargate (ALB :8080) and on EKS (ALB :8081).`,
    `EKS cluster ${K.cluster} (Kubernetes ${K.version}): managed node group ${K.nodes} × ${K.node_type} in both private subnets; Deployment, NodePort Service, PodDisruptionBudget; Pod Identity instead of keys.`,
    `HorizontalPodAutoscaler under load: ${K.pods_start} → ${K.pods_max} pods, ${Number(K.requests).toLocaleString("en-US")} requests, ${K.errors} errors, back to ${K.pods_end} pods afterwards.`,
  ], 0.6, 5.1, 12.1, 1.9, 15, "eks-bullets");
  s.addNotes("Kubernetes part: the same Docker image as Fargate runs as a Kubernetes Deployment on Amazon EKS. The batch worker deploys it with kubectl (jobs/deploy_eks.sh, manifests in infra/k8s/gateway.yaml). The ALB sends port 8081 to the NodePort service on the EKS nodes. The HorizontalPodAutoscaler (metrics-server) added pods when CPU passed 60% of the request. Show: EKS console → cluster semcache-eks → Resources → Pods, and http://<ALB>:8081/healthz returning provider Amazon EKS with the pod and node.");
}

// ---- 5 dataset --------------------------------------------------------------------------------
s = content("Cloud implementation", "Dataset prepared on EC2, stored in Amazon S3");
const dd = D.data;
const rows = [["Raw Quora question pairs", dd.raw_pairs], ["Clean pairs", dd.clean_pairs], ["Unique questions", dd.unique_questions],
  ["Duplicate clusters (ground truth)", dd.clusters], ["Tune / test pairs", `${dd.tune_pairs.toLocaleString("en-US")} / ${dd.test_pairs.toLocaleString("en-US")}`],
  ["Fine-tuning pairs (cluster-disjoint)", dd.train_pairs], ["Eviction workload requests", dd.stream_requests]];
s.addTable([[{ text: "Step", options: { bold: true, color: C.background1, fill: { color: C.text2 } } },
  { text: "Count", options: { bold: true, color: C.background1, fill: { color: C.text2 }, align: "right" } }],
  ...rows.map(([k, v]) => [{ text: k }, { text: typeof v === "number" ? v.toLocaleString("en-US") : v, options: { align: "right" } }])],
  { x: 0.6, y: 1.6, w: 6.6, colW: [4.4, 2.2], fontSize: 15, color: C.text1, border: { type: "solid", pt: 0.5, color: "D5DEE7" },
    rowH: 0.55, objectName: "dataset-table" });
const containers = [["raw/", "unchanged QQP copy (SHA-256 recorded)"], ["processed/", "clean tables, splits, workload, embeddings, fine-tuned model"],
  ["results/<run>/", "every metric, figure and log of a run"], ["deploy/", "code archive, venv and gateway config"]];
containers.forEach(([k, v], i) => {
  const y = 1.6 + i * 1.3;
  card(s, 7.7, y, 5.0, 1.1, `container-${i}`);
  s.addText([{ text: k, options: { bold: true, color: C.accent1, breakLine: true, fontSize: 16 } }, { text: v, options: { fontSize: 14 } }],
    { x: 7.95, y: y + 0.1, w: 4.6, h: 0.9, color: C.text1, valign: "middle", margin: 0, isTextBox: true, objectName: `container-text-${i}` });
});
s.addNotes(`The EC2 worker downloads QQP through the NAT gateway straight into S3 raw/ and processes it from there. Questions linked by duplicate labels form ${dd.clusters.toLocaleString("en-US")} clusters; a cache hit is correct when the cached question is in the same cluster.`);

// ---- 6 training -------------------------------------------------------------------------------
s = content("Cloud implementation", "Training the embedder on Amazon EC2");
s.addChart(pres.charts.LINE, [{ name: "training loss", labels: D.ftlog.step.map((st) => (st % 250 === 0 ? String(st) : "")),
  values: D.ftlog.loss }],
  chartBase({ x: 0.6, y: 1.5, w: 7.6, h: 5.3, title: "OnlineContrastiveLoss per logged training step", chartColors: [HEX.accent1],
    lineSize: 2, lineDataSymbol: "none", showLegend: false, valAxisLabelFormatCode: "0.00", objectName: "loss-chart" }));
const ft = D.finetune;
stat(s, 8.6, 1.5, 4.1, `${(ft.train_seconds / 60).toFixed(0)} min`, `on ${D.aws.instance_type} (2 vCPU, no GPU)`, "stat-train-time");
stat(s, 8.6, 3.3, 4.1, ft.steps.toLocaleString("en-US"), `steps · ${ft.train_pairs.toLocaleString("en-US")} pairs · batch ${ft.batch_size}`, "stat-steps");
stat(s, 8.6, 5.1, 4.1, `${ft.first_logged_loss.toFixed(3)} → ${ft.final_logged_loss.toFixed(3)}`, "training loss, first → last logged step", "stat-loss", C.accent2, 30);

// ---- 7 results --------------------------------------------------------------------------------
pres.addSection({ title: "Results" });
s = content("Results", "Proposed cache vs baselines");
const SHORT = { "No cache": "No cache", "Exact match": "Exact", "GPTCache-style τ=0.70": "GPTCache 0.70",
  "Calibration only": "Calibration", "Fine-tune only": "Fine-tune", "Proposed": "Proposed" };
const names = D.methods.map((x) => SHORT[x.name] || x.name);
const barColors = names.map((n) => (n === "Proposed" ? HEX.accent2 : n.includes("only") ? HEX.accent3 : HEX.accent4));
s.addText(`GPTCache-style τ=0.70 answers ${pct(G.hit, 0)} from the cache, but ${pct(G.err, 0)} of all answers are wrong. ` +
  `The proposed cache keeps wrong answers at ${pct(P.err, 1)} (hit precision ${pct(P.prec, 0)}).`,
  { x: 0.6, y: 1.3, w: 12.1, h: 0.5, fontSize: 16, color: C.text1, margin: 0, isTextBox: true, objectName: "results-takeaway" });
s.addChart(pres.charts.BAR, [{ name: "hit rate", labels: names, values: D.methods.map((x) => x.hit) }],
  chartBase({ x: 0.6, y: 1.9, w: 6.0, h: 4.95, barDir: "col", title: "Requests answered from the cache (test split)",
    chartColors: barColors, showValue: true, dataLabelPosition: "outEnd", dataLabelFormatCode: "0.0%",
    valAxisLabelFormatCode: "0%", showLegend: false, barGapWidthPct: 60, objectName: "hit-chart" }));
s.addChart(pres.charts.BAR, [{ name: "wrong answers", labels: names, values: D.methods.map((x) => x.err) }],
  chartBase({ x: 6.75, y: 1.9, w: 6.0, h: 4.95, barDir: "col", title: "Wrong answers served (share of all requests)",
    chartColors: barColors, showValue: true, dataLabelPosition: "outEnd", dataLabelFormatCode: "0.00%",
    valAxisLabelFormatCode: "0%", showLegend: false, barGapWidthPct: 60, objectName: "err-chart" }));
s.addNotes(`Held-out test split, ${dd.test_pairs.toLocaleString("en-US")} requests. GPTCache-style τ=0.70 hits ${pct(G.hit)} but ${pct(G.err, 2)} of answers are wrong. Calibration alone and fine-tuning alone are the ablations; the proposed configuration combines both.`);

// ---- 8 threshold dial -------------------------------------------------------------------------
s = content("Results", "The threshold trades savings for errors");
const lab = D.sweep.minilm.t.map((t) => (Math.round(t * 100) % 10 === 0 ? t.toFixed(1) : ""));
const series = (key) => Object.keys(D.sweep).map((k) => ({ name: D.labels[k], labels: lab, values: D.sweep[k][key] }));
const modelColors = [HEX.accent4, HEX.accent5, HEX.accent2];
s.addChart(pres.charts.LINE, series("hit"), chartBase({ x: 0.6, y: 1.5, w: 6.0, h: 4.6, title: "Hit rate vs threshold τ",
  chartColors: modelColors, lineSize: 2, lineDataSymbol: "none", valAxisLabelFormatCode: "0%", showLegend: true,
  legendPos: "b", legendFontSize: 11, objectName: "sweep-hit" }));
s.addChart(pres.charts.LINE, series("err"), chartBase({ x: 6.75, y: 1.5, w: 6.0, h: 4.6, title: "Wrong answers vs threshold τ",
  chartColors: modelColors, lineSize: 2, lineDataSymbol: "none", valAxisLabelFormatCode: "0%", showLegend: true,
  legendPos: "b", legendFontSize: 11, objectName: "sweep-err" }));
s.addText(`Selected on tune data, reported on test data: τ* = ${D.tau.minilm_ft.toFixed(2)} (fine-tuned) and ${D.tau.minilm.toFixed(2)} (off-the-shelf) for a ${pct(D.eps, 0)} error budget.`,
  { x: 0.6, y: 6.25, w: 12.1, h: 0.55, fontSize: 15, color: C.text1, margin: 0, isTextBox: true, objectName: "sweep-note" });

// ---- 9 cost & latency -------------------------------------------------------------------------
s = content("Results", "Lower cost and faster answers");
stat(s, 0.6, 1.5, 3.9, pct(P.red), `less LLM spend with the proposed cache (${D.llm} prices)`, "stat-red", C.accent2);
stat(s, 0.6, 3.3, 3.9, `${usd(P.cost)}`, `per 100k requests, vs ${usd(D.no_cache_cost)} with no cache`, "stat-cost100k");
stat(s, 0.6, 5.1, 3.9, `${(L.no_cache_llm.p50 / Math.max(L.semantic_hit.p50, 1)).toFixed(0)}×`, "faster median response on a cache hit", "stat-speed");
const latLabels = ["Cache hit", "Cache miss", "No cache (LLM)"];
s.addChart(pres.charts.BAR, [{ name: "median", labels: latLabels, values: [L.semantic_hit.p50, L.semantic_miss.p50, L.no_cache_llm.p50] }],
  chartBase({ x: 4.85, y: 1.55, w: 7.9, h: 5.25, barDir: "bar", title: "Median end-to-end latency on AWS (ms)",
    chartColors: [HEX.accent1, HEX.accent4, HEX.accent4], showValue: true, dataLabelPosition: "outEnd", dataLabelFormatCode: "#,##0",
    valAxisLabelFormatCode: "#,##0", showLegend: false, barGapWidthPct: 70, objectName: "latency-chart" }));
s.addNotes(`Latency measured through the deployed API with real ${D.llm} calls: hit p50 ${ms(L.semantic_hit.p50)}, miss p50 ${ms(L.semantic_miss.p50)}, LLM p50 ${ms(L.no_cache_llm.p50)}. Mean tokens per call: ${D.tokens.prompt_mean.toFixed(0)} in / ${D.tokens.completion_mean.toFixed(0)} out.`);

// ---- 10 eviction ------------------------------------------------------------------------------
s = content("Results", "Eviction under limited memory");
const caps = D.eviction.lru.map((r) => r[0].toLocaleString("en-US"));
s.addChart(pres.charts.LINE, ["lru", "lfu", "fifo"].map((p) => ({ name: p.toUpperCase(), labels: caps, values: D.eviction[p].map((r) => r[1]) })),
  chartBase({ x: 0.6, y: 1.5, w: 7.9, h: 5.3, title: "Hit rate by cache capacity (50,000-request workload)",
    chartColors: [HEX.accent4, HEX.accent2, HEX.accent5], lineSize: 2, lineDataSymbol: "circle", lineDataSymbolSize: 8,
    valAxisLabelFormatCode: "0%", showLegend: true, legendPos: "b", legendFontSize: 12, objectName: "eviction-chart" }));
const smallest = (p) => D.eviction[p][0][1];
bullets(s, [
  `At the smallest cache (${caps[0]} entries): LFU ${pct(smallest("lfu"))}, LRU ${pct(smallest("lru"))}, FIFO ${pct(smallest("fifo"))}.`,
  `Upper bound with perfect matching and unlimited memory: ${pct(D.oracle)}.`,
  "Popular questions return often while one-off questions never do, so keeping frequently used entries pays off.",
], 8.85, 1.6, 3.9, 5.1, 16, "eviction-bullets");

// ---- 11 demo ----------------------------------------------------------------------------------
pres.addSection({ title: "Wrap-up" });
s = content("Wrap-up", "Live demo on AWS");
const demo = [["AWS console", "CloudFormation stack, EC2 + Auto Scaling, VPC, S3 bucket, CloudWatch dashboard"],
  ["CloudShell", "bash infra/aws/status.sh — targets, pipeline log in CloudWatch, no SSH"],
  ["Demo page", "ask a question, then a paraphrase: the second answer is a cache hit"],
  ["Results dashboard", "/results — tables, figures and logs of the run"]];
demo.forEach(([k, v], i) => {
  const y = 1.6 + i * 1.3;
  card(s, 0.6, y, 12.1, 1.1, `demo-${i}`);
  s.addShape(pres.shapes.OVAL, { x: 0.85, y: y + 0.27, w: 0.56, h: 0.56, fill: { color: C.accent1 }, line: { color: C.accent1 }, objectName: `demo-dot-${i}` });
  s.addText(String(i + 1), { x: 0.85, y: y + 0.27, w: 0.56, h: 0.56, fontSize: 16, bold: true, align: "center", valign: "middle",
    color: C.background1, margin: 0, isTextBox: true, objectName: `demo-num-${i}` });
  s.addText([{ text: k + "  ", options: { bold: true, color: C.text2 } }, { text: v }], { x: 1.7, y: y + 0.15, w: 10.8, h: 0.8,
    fontSize: 17, color: C.text1, valign: "middle", margin: 0, isTextBox: true, objectName: `demo-text-${i}` });
});

// ---- 12 limitations ---------------------------------------------------------------------------
s = content("Wrap-up", "Limitations and next steps");
card(s, 0.6, 1.55, 5.95, 5.2, "limits-card");
card(s, 6.75, 1.55, 5.95, 5.2, "next-card");
s.addText("Limitations", { x: 0.9, y: 1.75, w: 5.4, h: 0.5, fontSize: 20, bold: true, color: C.text2, margin: 0, isTextBox: true, objectName: "limits-head" });
bullets(s, [`Error budget set on tune data: ${pct(P.err, 1)} wrong on test`, "Correctness judged by noisy QQP duplicate labels",
  "Synthetic popularity in the eviction workload", `Latency from ${D.live_pairs} live pairs; depends on Bedrock load`,
  "Free plan: 2-vCPU instance types, no GPU, one epoch"],
  0.9, 2.35, 5.4, 4.2, 16, "limits-bullets");
s.addText("Next steps", { x: 7.05, y: 1.75, w: 5.4, h: 0.5, fontSize: 20, bold: true, color: C.text2, margin: 0, isTextBox: true, objectName: "next-head" });
bullets(s, ["Per-prompt thresholds with an error guarantee (vCache)", "Real user traffic with sessions and follow-up questions",
  "Shared cache (ElastiCache) for all instances; TLS on the ALB", "Larger training set and GPU fine-tuning"],
  7.05, 2.35, 5.4, 4.2, 16, "next-bullets");

// ---- 13 conclusion ----------------------------------------------------------------------------
s = pres.addSlide({ masterName: "DARK_TITLE", sectionTitle: "Wrap-up" });
s.addText("A fine-tuned, error-budgeted semantic cache", { placeholder: "title" });
s.addText([
  { text: `${pct(P.hit)} of requests served from the cache with ${pct(P.err, 2)} wrong answers (GPTCache-style: ${pct(G.hit)} / ${pct(G.err, 2)})`, options: { bullet: true, breakLine: true } },
  { text: `${pct(P.red)} lower LLM cost; cache hits ${(L.no_cache_llm.p50 / Math.max(L.semantic_hit.p50, 1)).toFixed(0)}× faster than an LLM call`, options: { bullet: true, breakLine: true } },
  { text: "Data, training, experiments and serving all executed on AWS (EC2, S3, Bedrock, ALB, Auto Scaling, Docker on Fargate and Kubernetes on EKS)", options: { bullet: true, breakLine: true } },
  { text: "Questions?", options: { bold: true } },
], { placeholder: "body" });

(async () => {
  await pres.writeFile({ fileName: OUT });
  await applyTheme(OUT, THEME);
  console.log("[slides] wrote " + OUT);
})().catch((e) => { console.error(e); process.exit(1); });

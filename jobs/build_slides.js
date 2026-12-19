// Presentation generator (pptxgenjs), run ON THE EC2 WORKER by jobs/build_slides.py.
// Usage: node build_slides.js slides_data.json out.pptx
// Structure follows the course's required presentation outline (15 sections, 15-20 slides, 10 minutes):
//  1 title+team · 2 problem/objectives/motivation · 3 related work+gap · 4 dataset · 5 methodology+implementation ·
//  6 cloud services (why + service model) · 7 architecture · 8 deployment+demo · 9 security ·
//  10 scalability/reliability/monitoring · 11 setup/metrics/results vs baseline · 12 discussion/limitations/future ·
//  13 team roles · 14 conclusion · 15 references. Console screenshots are the deployment evidence.
const fs = require("fs");
const path = require("path");
const pptxgen = require("pptxgenjs");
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
const num = (x) => Number(x).toLocaleString("en-US");

// ---- layouts ---------------------------------------------------------------------------------
pres.defineSlideMaster({
  title: "DARK_TITLE",
  background: { color: C.text2 },
  objects: [
    { placeholder: { options: { name: "title", type: "title", x: 0.8, y: 1.6, w: 11.7, h: 2.0, fontSize: 40, bold: true,
        color: C.background1, valign: "bottom", margin: 0 }, text: "" } },
    { placeholder: { options: { name: "body", type: "body", x: 0.8, y: 3.85, w: 11.7, h: 2.9, fontSize: 18,
        color: C.background2, valign: "top", margin: 0 }, text: "" } },
  ],
});
pres.defineSlideMaster({
  title: "CONTENT",
  background: { color: C.background1 },
  margin: [0.5, 0.6, 0.6, 0.6],
  objects: [
    { placeholder: { options: { name: "title", type: "title", x: 0.6, y: 0.42, w: 12.1, h: 0.85, fontSize: 32, bold: true,
        color: C.text2, valign: "middle", margin: 0 }, text: "" } },
    { text: { text: "CS489 · Semantic caching on Amazon Web Services", options: { x: 0.6, y: 7.0, w: 7, h: 0.3,
        fontSize: 10, color: C.accent4, margin: 0 } } },
  ],
  slideNumber: { x: 12.2, y: 7.0, w: 0.5, h: 0.3, fontSize: 10, color: C.accent4 },
});

function content(section, part, title, kicker) {
  const s = pres.addSlide({ masterName: "CONTENT", sectionTitle: section });
  s.addText(kicker, { x: 0.6, y: 0.16, w: 9, h: 0.3, fontSize: 12, bold: true, color: C.accent1, margin: 0,
    isTextBox: true, objectName: `kicker-${part}` });
  s.addText(title, { placeholder: "title" });
  return s;
}
function card(s, x, y, w, h, name, color) {
  s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x, y, w, h, rectRadius: 0.1, fill: { color: color || C.background2 },
    line: { color: color || C.background2 }, objectName: name });
}
function heading(s, text, x, y, w, name, size = 17) {
  s.addText(text, { x, y, w, h: 0.4, fontSize: size, bold: true, color: C.text2, margin: 0, isTextBox: true, objectName: name });
}
function stat(s, x, y, w, h, value, label, name, color, size = 34) {
  card(s, x, y, w, h, name);
  s.addText(value, { x: x + 0.2, y: y + 0.1, w: w - 0.4, h: h * 0.52, fontSize: size, bold: true, color: color || C.accent1,
    fontFace: "+mj-lt", margin: 0, valign: "middle", isTextBox: true, objectName: name + "-value" });
  s.addText(label, { x: x + 0.2, y: y + h * 0.58, w: w - 0.4, h: h * 0.38, fontSize: 12.5, color: C.text1, margin: 0,
    valign: "top", isTextBox: true, objectName: name + "-label" });
}
function bullets(s, items, x, y, w, h, size = 16, name = "bullets") {
  s.addText(items.map((t, i) => ({ text: t, options: { bullet: true, breakLine: i < items.length - 1, paraSpaceAfter: 6 } })),
    { x, y, w, h, fontSize: size, color: C.text1, valign: "top", isTextBox: true, objectName: name });
}
function notes(s, speaker, text) { s.addNotes(`Speaker: ${speaker}. ${text}`); }

// image size from the PNG / JPEG header, so pictures keep their aspect ratio inside a box
function imgSize(file) {
  const b = fs.readFileSync(file);
  if (b[0] === 0x89 && b[1] === 0x50) return { w: b.readUInt32BE(16), h: b.readUInt32BE(20) };
  let i = 2;
  while (i < b.length) {
    if (b[i] !== 0xff) { i++; continue; }
    const m = b[i + 1];
    if ((m >= 0xc0 && m <= 0xc3) || (m >= 0xc5 && m <= 0xc7) || (m >= 0xc9 && m <= 0xcb) || (m >= 0xcd && m <= 0xcf)) {
      return { w: b.readUInt16BE(i + 7), h: b.readUInt16BE(i + 5) };
    }
    i += 2 + b.readUInt16BE(i + 2);
  }
  return { w: 4, h: 3 };
}
// fit an image into a box (centred), optional thin frame for console screenshots and a caption underneath
function pic(s, file, x, y, bw, bh, name, alt, opts = {}) {
  if (!file || !fs.existsSync(file)) { console.log(`[slides] missing picture ${file}`); return null; }
  const { w, h } = imgSize(file);
  const r = w / h;
  let iw = bw, ih = bw / r;
  if (ih > bh) { ih = bh; iw = bh * r; }
  const ix = opts.left ? x : x + (bw - iw) / 2, iy = y;
  s.addImage({ path: file, x: ix, y: iy, w: iw, h: ih, altText: alt, objectName: name });
  if (opts.frame) {
    s.addShape(pres.shapes.RECTANGLE, { x: ix, y: iy, w: iw, h: ih, fill: { color: "FFFFFF", transparency: 100 },
      line: { color: "B8C4CF", width: 0.75 }, objectName: name + "-frame" });
  }
  if (opts.caption) {
    s.addText(opts.caption, { x: opts.left ? ix : x, y: iy + ih + 0.04, w: opts.left ? Math.max(iw, 2.2) : bw, h: 0.4,
      fontSize: 9.5, italic: true, color: C.accent4, align: opts.left ? "left" : "center", valign: "top", margin: 0,
      isTextBox: true, objectName: name + "-caption" });
  }
  return { x: ix, y: iy, w: iw, h: ih };
}
const shot = (f) => path.join(D.shots, f);
const fig = (f) => path.join(D.figures, f);

const head = (t) => ({ text: t, options: { bold: true, color: C.background1, fill: { color: C.text2 } } });
function table(s, header, rows, x, y, colW, size, name, rowH) {
  s.addTable([header.map(head), ...rows.map((r) => r.map((c) => (typeof c === "object" ? c : { text: String(c) })))],
    { x, y, w: colW.reduce((a, b) => a + b, 0), colW, fontSize: size, color: C.text1, valign: "middle",
      border: { type: "solid", pt: 0.5, color: "D5DEE7" }, rowH, margin: 0.05, objectName: name });
}

const axisFont = { catAxisLabelFontFace: "+mn-lt", valAxisLabelFontFace: "+mn-lt", dataLabelFontFace: "+mn-lt",
  titleFontFace: "+mn-lt", legendFontFace: "+mn-lt" };
function chartBase(extra) {
  return Object.assign({
    catAxisLabelColor: "555555", valAxisLabelColor: "555555", catAxisLabelFontSize: 11, valAxisLabelFontSize: 11,
    valGridLine: { color: "E3E8EE", size: 0.75 }, catGridLine: { style: "none" },
    showTitle: true, titleFontSize: 13, titleColor: HEX.dk2, dataLabelColor: "333333", dataLabelFontSize: 10.5,
  }, axisFont, extra);
}

const m = Object.fromEntries(D.methods.map((x) => [x.name, x]));
const P = m["Proposed"], G = m["GPTCache-style τ=0.70"], X = m["Exact match"];
const L = D.latency;
const dd = D.data;
const K = D.eks;
const speedup = (L.no_cache_llm.p50 / Math.max(L.semantic_hit.p50, 1)).toFixed(0);
const ALB = (D.alb || "http://<ALB>").replace(/^http:\/\//, "");
let s;

// =========================== 1 · Project title and team members ===============================
pres.addSection({ title: "Introduction" });
s = pres.addSlide({ masterName: "DARK_TITLE", sectionTitle: "Introduction" });
s.addText("1 · Project title and team members", { x: 0.8, y: 0.6, w: 9, h: 0.35, fontSize: 13, bold: true,
  color: C.accent2, margin: 0, isTextBox: true, objectName: "kicker-1" });
s.addText(D.meta.title, { placeholder: "title" });
s.addText([
  { text: `${D.meta.course} · ${D.meta.project_number || "Project 4"} · ${D.meta.phase}`, options: { breakLine: true } },
  { text: `Team: ${D.meta.team.map((t) => `${t.name} (${t.id})`).join("   ·   ")}`, options: { breakLine: true, bold: true } },
  { text: `Supervisor: ${D.meta.supervisor} · ${D.meta.university}`, options: { breakLine: true } },
  { text: `Built and run on Amazon Web Services · ${D.aws.region} (Stockholm) · ${D.meta.submission_date}` },
], { placeholder: "body" });
notes(s, "Eslam", "Introduce the project and the team (about 20 s). Everything shown today was deployed and run on AWS; nothing was processed on a laptop.");

// =========================== 2 · Problem, objectives, motivation ===============================
s = content("Introduction", 2, "Every LLM call costs money and time", "2 · Problem statement, objectives and motivation");
stat(s, 0.6, 1.45, 3.9, 1.55, usd(D.no_cache_cost), `per 100,000 requests to ${D.llm} without a cache (measured tokens × AWS price)`, "stat-cost");
stat(s, 4.75, 1.45, 3.9, 1.55, ms(L.no_cache_llm.p50), "median time of one LLM call, measured through our load balancer", "stat-latency");
stat(s, 8.9, 1.45, 3.85, 1.55, "≈31%", "of user queries resemble an earlier one (MeanCache [1])", "stat-repeat", C.accent2);
const cols2 = [
  ["Problem", [`Exact-match caches miss paraphrases: only ${pct(X.hit)} hits on our data.`,
    "Semantic caches reuse answers for similar questions, but a fixed threshold returns many wrong answers.",
    "No control over the wrong-answer rate."]],
  ["Objectives", ["Semantic-cache gateway in front of Amazon Bedrock.",
    "Fine-tune the embedding model on AWS (EC2).",
    `Choose the threshold from an explicit ${pct(D.eps, 0)} wrong-answer budget.`,
    "Deploy, scale and measure it entirely on AWS."]],
  ["Motivation", ["Every avoided call saves tokens and ~0.4 s.",
    "Many real prompts repeat earlier ones in other words.",
    "Course goal: a real cloud workload, not a laptop demo."]],
];
cols2.forEach(([h, items], i) => {
  const x = 0.6 + i * 4.1;
  card(s, x, 3.2, 3.95, 3.6, `col2-${i}`);
  heading(s, h, x + 0.2, 3.32, 3.55, `col2-head-${i}`);
  bullets(s, items, x + 0.2, 3.8, 3.6, 2.95, 15, `col2-bullets-${i}`);
});
notes(s, "Mazen", "The numbers are measured on our deployment, not quoted. Objectives: a gateway that reuses answers, a fine-tuned embedder, a threshold chosen from an error budget, and a full AWS deployment.");

// =========================== 3 · Related work and research gap ===============================
s = content("Introduction", 3, "What exists, and the gap we address", "3 · Related work and research gap");
table(s, ["Work", "Approach", "What is missing"], [
  ["GPTCache [10]", "Embeddings in a vector store, one fixed threshold (0.70 recommended by its authors)", "No control of wrong answers"],
  ["MeanCache [1]", "User-side cache, federated learning, fixed τ = 0.83", "Fixed threshold"],
  ["Gill et al. [2]", "Small fine-tuned embedding models beat larger general ones", "Pair classification only, no deployed cache"],
  ["Ghaffari et al. [3]", "Ensemble of several embedding models", "Embedding cost × number of models"],
  ["Liu et al. [4]", "Eviction policies for semantic caches (theory)", "Small synthetic query set"],
  ["vCache [5]", "Per-prompt thresholds with an error guarantee", "Needs an LLM judge and large GPUs"],
], 0.6, 1.45, [2.2, 6.0, 3.9], 12.5, "related-table", 0.5);
card(s, 0.6, 5.2, 12.1, 1.6, "gap-card", "FFF4E0");
s.addText([
  { text: "Research gap → our work  ", options: { bold: true, color: C.text2 } },
  { text: "one cheap embedding model fine-tuned on the cloud + one threshold chosen from an explicit wrong-answer budget on held-out data, evaluated end to end on AWS with measured cost, latency, eviction and autoscaling." },
], { x: 0.85, y: 5.3, w: 11.6, h: 1.4, fontSize: 15, color: C.text1, valign: "middle", margin: 0, isTextBox: true, objectName: "gap-text" });
notes(s, "Mazen", "One slide of related work: fixed thresholds (GPTCache, MeanCache) give no error control; vCache gives guarantees but needs an LLM judge and GPUs. Our gap: cheap, budgeted, and evaluated on a real cloud deployment.");

// =========================== 4 · Dataset description and source ===============================
pres.addSection({ title: "Data and method" });
s = content("Data and method", 4, "Quora Question Pairs, processed on EC2, stored in S3", "4 · Dataset description and source");
s.addText([
  { text: "Source: ", options: { bold: true } },
  { text: "Quora Question Pairs (QQP, GLUE) from Hugging Face nyu-mll/glue [6] — question pairs labelled duplicate / not duplicate. The EC2 worker downloads it straight into S3 raw/." },
], { x: 0.6, y: 1.4, w: 6.7, h: 0.85, fontSize: 13, color: C.text1, valign: "top", margin: 0, isTextBox: true, objectName: "data-source" });
table(s, ["Step", "Count"], [
  ["Raw question pairs", num(dd.raw_pairs)], ["Clean pairs", num(dd.clean_pairs)], ["Unique questions", num(dd.unique_questions)],
  ["Duplicate clusters (ground truth)", num(dd.clusters)], ["Tune / test pairs", `${num(dd.tune_pairs)} / ${num(dd.test_pairs)}`],
  ["Fine-tuning pairs (cluster-disjoint)", num(dd.train_pairs)], ["Eviction workload requests", num(dd.stream_requests)],
].map(([k, v]) => [{ text: k }, { text: v, options: { align: "right" } }]), 0.6, 2.35, [4.6, 2.1], 13, "dataset-table", 0.42);
bullets(s, ["A cache hit is correct when the cached question is in the same duplicate cluster.",
  "S3 layout: raw/ (unchanged copy, SHA-256), processed/ (splits, embeddings, model), results/<run>/."],
  0.6, 5.85, 6.7, 1.0, 12.5, "data-notes");
pic(s, shot("08_s3_layout.jpg"), 7.6, 1.4, 5.1, 5.15, "s3-shot", "S3 bucket layout", { frame: true,
  caption: "Console: S3 bucket semcache-data-… with raw/, processed/, results/, deploy/" });
notes(s, "Mazen", `QQP: ${num(dd.raw_pairs)} pairs. Duplicate labels are joined into ${num(dd.clusters)} clusters, which gives the ground truth for correct and wrong hits. Splits are cluster-disjoint so the fine-tuned model never sees test questions.`);

// =========================== 5 · Methodology ===============================
s = content("Data and method", 5, "How the cache answers a prompt", "5 · Methodology and implementation details (1/2)");
const steps = ["Prompt arrives at the gateway (FastAPI)", "Embed with the fine-tuned MiniLM", "FAISS: nearest cached prompt",
  `Similarity ≥ τ* (${D.tau.minilm_ft.toFixed(2)})?`, "Hit: cached answer · Miss: Amazon Bedrock, then cache it"];
const bw = 2.25, gap = 0.2;
steps.forEach((t, i) => {
  const x = 0.6 + i * (bw + gap);
  card(s, x, 1.45, bw, 1.75, `step-${i + 1}`);
  s.addShape(pres.shapes.OVAL, { x: x + 0.18, y: 1.6, w: 0.48, h: 0.48, fill: { color: i === 3 ? C.accent2 : C.accent1 },
    line: { color: i === 3 ? C.accent2 : C.accent1 }, objectName: `step-dot-${i + 1}` });
  s.addText(String(i + 1), { x: x + 0.18, y: 1.6, w: 0.48, h: 0.48, fontSize: 15, bold: true, align: "center",
    valign: "middle", color: C.background1, margin: 0, isTextBox: true, objectName: `step-num-${i + 1}` });
  s.addText(t, { x: x + 0.18, y: 2.18, w: bw - 0.36, h: 0.95, fontSize: 13, color: C.text1, valign: "top", margin: 0,
    isTextBox: true, objectName: `step-text-${i + 1}` });
});
card(s, 0.6, 3.4, 5.95, 3.4, "baselines-card");
heading(s, "Baselines (same code and data)", 0.85, 3.52, 5.5, "baselines-head");
bullets(s, ["No cache: every request calls the LLM", "Exact-match cache: identical normalised text only",
  "GPTCache-style: off-the-shelf MiniLM, fixed τ = 0.70 [10]",
  "Ablations: calibration only · fine-tuning only"], 0.85, 4.0, 5.5, 2.7, 16, "baselines-bullets");
card(s, 6.75, 3.4, 5.95, 3.4, "proposed-card", "E3F2F3");
heading(s, "Proposed", 7.0, 3.52, 5.5, "proposed-head");
bullets(s, [`MiniLM fine-tuned on Amazon EC2 with ${num(D.finetune.train_pairs)} pairs (contrastive loss, 1 epoch)`,
  `τ* = lowest threshold whose wrong-answer rate on held-out tune data is ≤ ${pct(D.eps, 0)}`,
  "Bounded memory: LRU, LFU and FIFO eviction compared (LFU chosen)"], 7.0, 4.0, 5.5, 2.7, 16, "proposed-bullets");
notes(s, "Mazen", "The gateway embeds the prompt, finds the nearest cached prompt with FAISS and reuses the answer only above τ*. Two changes against GPTCache-style caching: a fine-tuned embedder and a threshold chosen from an error budget.");

// =========================== 5 · Implementation ===============================
s = content("Data and method", 6, "Implementation: a cloud pipeline on Amazon EC2", "5 · Methodology and implementation details (2/2)");
s.addChart(pres.charts.LINE, [{ name: "training loss", labels: D.ftlog.step.map((st) => (st % 250 === 0 ? String(st) : "")),
  values: D.ftlog.loss }],
  chartBase({ x: 0.6, y: 1.4, w: 6.3, h: 3.4, title: "Fine-tuning loss on the EC2 worker (OnlineContrastiveLoss)",
    chartColors: [HEX.accent1], lineSize: 2, lineDataSymbol: "none", showLegend: false, valAxisLabelFormatCode: "0.00",
    objectName: "loss-chart" }));
const ft = D.finetune;
stat(s, 0.6, 5.0, 2.0, 1.8, `${(ft.train_seconds / 60).toFixed(0)} min`, `on ${D.aws.instance_type}, no GPU`, "stat-train", C.accent1, 24);
stat(s, 2.75, 5.0, 2.0, 1.8, num(ft.steps), `steps, batch ${ft.batch_size}`, "stat-steps", C.accent1, 24);
stat(s, 4.9, 5.0, 2.0, 1.8, `${ft.first_logged_loss.toFixed(2)}→${ft.final_logged_loss.toFixed(2)}`, "loss, first → last", "stat-loss", C.accent2, 22);
heading(s, "Code (Python 3.12)", 7.25, 1.42, 5.4, "impl-head-1", 16);
bullets(s, ["sentence-transformers + PyTorch (CPU), FAISS, pandas, boto3, FastAPI",
  "src/semcache: S3 storage, cache + eviction, embedder, Bedrock client",
  "service/: gateway API, demo page, results dashboard; Dockerfile",
  "infra/aws/: CloudFormation templates and CloudShell scripts; infra/k8s/: Kubernetes manifests"],
  7.25, 1.85, 5.45, 2.45, 12.5, "impl-bullets-1");
heading(s, "Pipeline on the EC2 worker (started via Systems Manager)", 7.25, 4.35, 5.45, "impl-head-2", 15);
bullets(s, ["prepare_data → finetune → embed → exp_threshold → exp_eviction → exp_latency → load_test → build_image → deploy_eks → report",
  "Every job writes env_<job>.json with the EC2 instance id and AZ, and its outputs to S3"],
  7.25, 4.8, 5.45, 2.0, 12.5, "impl-bullets-2");
notes(s, "Mazen", `The whole pipeline runs on the EC2 worker; the fine-tuning took ${(ft.train_seconds / 60).toFixed(0)} minutes on 2 vCPUs. Each job records the instance it ran on, which proves cloud execution.`);

// =========================== 6 · Cloud services (1/2) ===============================
pres.addSection({ title: "Cloud" });
s = content("Cloud", 7, "AWS services and why we chose them (1/2)", "6 · Cloud platform and services used · compute, containers and AI");
const svcHead = ["Service", "Used for", "Why this, not the alternative", "Model"];
const colS = [2.25, 2.85, 5.55, 1.45];
table(s, svcHead, [
  ["Amazon EC2 (m7i-flex.large worker)", "Data prep, fine-tuning, experiments, Docker build", "1.8-hour CPU jobs with 8 GiB RAM and full OS control — Lambda stops at 15 min; no GPU needed for a 22M-parameter model", "IaaS"],
  ["EC2 Auto Scaling + Application Load Balancer", "Gateway fleet, 2–4 instances in 2 AZs", "ALB: HTTP health checks, sticky sessions, one DNS name for EC2, Fargate and EKS — NLB is layer 4 only; one instance has no failover", "IaaS"],
  ["Amazon ECR", "Private Docker registry", "IAM access and image scanning in the same Region — Docker Hub is public and rate-limited", "PaaS"],
  ["Amazon ECS on AWS Fargate", "Gateway container (port 8080)", "Runs containers without managing servers — ECS on EC2 needs instances to patch", "Serverless"],
  ["Amazon EKS (Kubernetes)", "Same container on Kubernetes with an HPA (port 8081)", "Managed, highly available Kubernetes control plane — self-managed kubeadm on EC2 is fragile", "PaaS"],
  ["Amazon Bedrock (Nova Lite)", "The LLM behind the cache", "Pay per token, no GPU — hosting an open model needs GPU instances (not on the free plan)", "SaaS"],
  ["AWS Lambda + Amazon EventBridge", "Stop the idle worker every 15 min", "Runs ~1 s per call for almost nothing — a cron job would need an always-on server", "Serverless"],
], 0.6, 1.4, colS, 12.5, "services-1", [0.42, 0.76, 0.76, 0.62, 0.66, 0.66, 0.66, 0.66]);
notes(s, "Eslam", "For each service: what it does for us, why it beat the obvious alternative, and its service model. EC2 is IaaS because we need full control and long CPU jobs; Lambda only for the tiny idle-stopper; Bedrock because there is no GPU on the free plan.");

// =========================== 6 · Cloud services (2/2) ===============================
s = content("Cloud", 8, "AWS services and why we chose them (2/2)", "6 · Cloud platform and services used · data, network, security and operations");
table(s, svcHead, [
  ["Amazon S3", "Data lake: raw / processed / results, model, code", "Files (CSV, Parquet, models), durable and versioned — EBS belongs to one instance; RDS/DynamoDB not needed (no queries)", "IaaS (storage)"],
  ["Amazon VPC (subnets, NAT, IGW, S3 endpoint)", "Network isolation in 2 AZs", "Private subnets, no public IPs on instances — the default VPC puts instances on the internet", "IaaS (network)"],
  ["AWS IAM + EKS Pod Identity", "Roles for instances, tasks, pods, Lambda", "Short-lived credentials with least privilege — access keys can leak", "Security"],
  ["AWS Secrets Manager", "Demo API key", "Generated, encrypted, audited — a key in code or an .env file can leak", "SaaS"],
  ["AWS Systems Manager", "Run jobs and updates (no SSH)", "No open port, every command logged — SSH needs keys and port 22", "SaaS"],
  ["Amazon CloudWatch + SNS", "Logs, metrics, dashboard, alarms", "Built in, no servers — Prometheus/Grafana would need their own hosts", "SaaS"],
  ["AWS CloudFormation + CloudShell", "Infrastructure as code; browser shell", "Whole system reproducible with rollback — manual clicks are not; CloudShell keeps work off laptops", "IaC / SaaS"],
], 0.6, 1.4, colS, 12, "services-2", [0.42, 0.72, 0.66, 0.58, 0.58, 0.58, 0.58, 0.66]);
s.addText("No database service: the data are files in S3 and the cache index (FAISS) lives in memory, so RDS and DynamoDB were not needed; a shared ElastiCache cache is future work.",
  { x: 0.6, y: 6.25, w: 12.1, h: 0.6, fontSize: 12, italic: true, color: C.text1, margin: 0, isTextBox: true, objectName: "db-note" });
notes(s, "Eslam", "Storage, network, security and operations services. We did not use a database: everything is files in S3 and the vector index is in memory.");

// =========================== 7 · Architecture diagram ===============================
s = content("Cloud", 9, "Architecture: one VPC across two Availability Zones", "7 · Cloud architecture diagram (draw.io, official AWS icons)");
pic(s, fig(D.arch_png), 0.45, 1.35, 8.1, 5.55, "architecture", "AWS architecture and data flow", { left: true });
heading(s, "Data flow", 7.95, 1.4, 4.75, "flow-head", 16);
bullets(s, ["1  Users → Internet gateway → ALB (public subnets)",
  "2  ALB → gateways in the Auto Scaling group (private subnets, 2 AZs); :8080 → ECS Fargate; :8081 → EKS pods",
  "3  Cache miss → Amazon Bedrock via NAT",
  "4  Worker ↔ S3 through the gateway endpoint",
  "5  Worker downloads data via NAT",
  "6  EventBridge → Lambda stops the idle worker",
  "7  CloudShell → CloudFormation builds everything",
  "8  EKS control plane schedules pods"],
  7.95, 1.85, 4.75, 5.0, 12.5, "flow-bullets");
notes(s, "Eslam", "Walk the numbered flow. Only the ALB and NAT are public; all compute is in private subnets in two AZs. The diagram is generated from the deployed resources (aws_evidence.json), so it matches what is running.");

// =========================== 8 · Deployment and live demo ===============================
s = content("Cloud", 10, "Deployed with Infrastructure as Code; live on AWS", "8 · Deployment and live demo");
heading(s, "Deployment method: Infrastructure as Code (CloudFormation)", 0.6, 1.4, 7.0, "deploy-head", 16);
const dsteps = [["bash infra/aws/deploy.sh", "stack semcache — VPC, EC2, ASG, ALB, S3, IAM, ECS, Lambda, CloudWatch (64 resources)"],
  ["bash infra/aws/eks.sh deploy", "stack semcache-eks — EKS cluster, node group, Pod Identity, ALB :8081"],
  ["user data + bootstrap.sh", "each instance pulls the code archive from S3 and configures itself"],
  ["run-experiments.sh", "pipeline jobs on the worker through Systems Manager (no SSH)"],
  ["build_image · deploy_eks", "docker build → ECR → ECS Fargate and Kubernetes (kubectl apply)"]];
dsteps.forEach(([k, v], i) => {
  const y = 1.9 + i * 0.52;
  s.addText([{ text: `${i + 1}. ${k}  `, options: { bold: true, color: C.accent1, fontFace: "Consolas" } }, { text: v }],
    { x: 0.6, y, w: 7.0, h: 0.48, fontSize: 11.5, color: C.text1, valign: "middle", margin: 0, isTextBox: true, objectName: `deploy-step-${i}` });
});
card(s, 0.6, 4.6, 7.0, 2.2, "urls-card");
heading(s, "Working endpoints (live demo)", 0.85, 4.68, 6.5, "urls-head", 14);
s.addText([
  { text: "ALB  ", options: { bold: true } }, { text: `http://${ALB}`, options: { fontFace: "Consolas", breakLine: true } },
  { text: "/", options: { bold: true, fontFace: "Consolas" } }, { text: "  demo page on the EC2 Auto Scaling group", options: { breakLine: true } },
  { text: ":8080/", options: { bold: true, fontFace: "Consolas" } }, { text: "  same Docker image on ECS Fargate", options: { breakLine: true } },
  { text: ":8081/", options: { bold: true, fontFace: "Consolas" } }, { text: "  same Docker image on Kubernetes (EKS); /healthz shows the pod", options: { breakLine: true } },
  { text: "/results", options: { bold: true, fontFace: "Consolas" } }, { text: "  results dashboard (tables, figures, logs of the run)" },
], { x: 0.85, y: 5.1, w: 6.6, h: 1.65, fontSize: 12, color: C.text1, valign: "top", margin: 0, isTextBox: true,
  paraSpaceAfter: 3, objectName: "urls-text" });
pic(s, shot("15_cloudformation_resources.jpg"), 7.85, 1.4, 4.85, 5.15, "cfn-shot", "CloudFormation stack resources",
  { frame: true, caption: "Console: stack semcache, CREATE_COMPLETE, 64 resources" });
notes(s, "Eslam", "Deployment is Infrastructure as Code: two CloudFormation stacks from CloudShell, no manual setup and no CI server. LIVE DEMO (about 2 min): open the demo page, ask 'How can I learn Python quickly?' (miss, Bedrock, ~0.5 s), then 'What is the fastest way to learn Python?' (hit, ~20 ms). Show :8081/healthz: provider Amazon EKS, pod and node.");

// =========================== 9 · Security ===============================
s = content("Cloud", 11, "Security: IAM, encryption, network and secrets", "9 · Security");
const sec = [
  ["IAM and least privilege", ["One role per component: worker, web, ECS task, EKS pods (Pod Identity), Lambda",
    "No access keys anywhere", "S3 access only to the project's prefixes; Bedrock: one model"]],
  ["Encryption", ["At rest: S3 SSE-S3, encrypted EBS (worker, EKS nodes)",
    "In transit: bucket policy denies non-TLS; AWS APIs and Bedrock over HTTPS",
    "Demo ALB uses HTTP + API key; TLS (ACM) is the next step"]],
  ["Network", ["VPC with private subnets; only ALB and NAT are public",
    "Gateways: port 8000 / NodePort 30080 only from the ALB; worker: no inbound rule",
    "No SSH (Systems Manager), IMDSv2 required"]],
  ["Secrets management", ["Demo API key generated in Secrets Manager; Kubernetes Secret created from it",
    "Private config git-ignored; S3 Block Public Access on"]],
];
sec.forEach(([h, items], i) => {
  const x = 0.6 + (i % 2) * 3.65, y = 1.4 + Math.floor(i / 2) * 2.75;
  card(s, x, y, 3.5, 2.6, `sec-${i}`);
  heading(s, h, x + 0.18, y + 0.1, 3.2, `sec-head-${i}`, 14.5);
  bullets(s, items, x + 0.18, y + 0.5, 3.2, 2.05, 11.5, `sec-bullets-${i}`);
});
pic(s, shot("13_iam_least_privilege.jpg"), 8.05, 1.4, 4.65, 2.45, "iam-shot", "IAM least-privilege policy",
  { frame: true, caption: "Console: worker policy limited to project S3 prefixes" });
pic(s, shot("07_sg_worker_no_inbound.jpg"), 8.05, 4.2, 4.65, 2.45, "sg-shot", "Worker security group without inbound rules",
  { frame: true, caption: "Console: worker security group, no inbound rules" });
notes(s, "Eslam", "Four parts the evaluation asks for: IAM roles with least privilege, encryption at rest and in transit, network configuration, and secrets. Be honest: the demo endpoint is HTTP with an API key; TLS on the ALB is listed as future work.");

// =========================== 10 · Scalability ===============================
s = content("Cloud", 12, "Scaling out: EC2 Auto Scaling and Kubernetes HPA", "10 · Scalability, reliability and monitoring (1/2)");
pic(s, fig("fig10_autoscaling.png"), 0.6, 1.4, 6.15, 3.5, "asg-fig", "Auto Scaling group under load", { left: true });
bullets(s, [`EC2 Auto Scaling (target CPU ${D.cpu_target}%): ${D.load.instances_start} → ${D.load.max_in_service} instances across ${D.load.azs.join(" and ")} after ${D.load.scale_min.toFixed(1)} min`,
  `${D.load.concurrency} clients × ${D.load.minutes.toFixed(0)} min: ${num(D.load.requests)} requests, ${D.load.errors} errors, ${D.load.throughput_rps.toFixed(0)} req/s`,
  "The ALB spreads requests over both AZs and removes unhealthy targets"],
  0.6, 5.0, 6.15, 1.85, 12.5, "asg-bullets");
if (K) {
  pic(s, fig("fig11_eks_hpa.png"), 6.95, 1.4, 5.75, 1.75, "hpa-fig", "Kubernetes HorizontalPodAutoscaler", { left: true });
  bullets(s, [`Kubernetes on EKS: HorizontalPodAutoscaler (60% of CPU request) → ${K.pods_start} → ${K.pods_max} pods in ${Math.round(K.scale_s || 0)} s`,
    `${K.clients} clients × ${K.minutes.toFixed(0)} min: ${num(K.requests)} requests, ${K.errors} errors; back to ${K.pods_end} pods after the load`],
    6.95, 3.25, 5.75, 1.3, 12.5, "hpa-bullets");
}
pic(s, shot("19_asg_scale_out.jpg"), 6.95, 4.6, 2.75, 2.1, "asg-shot", "Auto Scaling activity history", { frame: true, left: true,
  caption: "Console: ASG activity 2 → 4" });
pic(s, shot("26_eks_pods_scaled_out.jpg"), 9.9, 4.6, 2.8, 2.1, "pods-shot", "EKS pods scaled out", { frame: true, left: true,
  caption: "Console: 4 gateway pods on EKS" });
notes(s, "Eslam", "Two kinds of horizontal scaling measured under real load: EC2 instances (Auto Scaling, target tracking on CPU) and Kubernetes pods (HPA). Both scaled out automatically and back in afterwards, without errors.");

// =========================== 10 · Reliability and monitoring ===============================
s = content("Cloud", 13, "Reliability and monitoring", "10 · Scalability, reliability and monitoring (2/2)");
pic(s, shot("22_cloudwatch_dashboard.jpg"), 0.6, 1.4, 5.6, 5.15, "dashboard-shot", "CloudWatch dashboard", { frame: true, left: true,
  caption: "Console: CloudWatch dashboard semcache-dashboard during the load test" });
heading(s, "Availability", 6.55, 1.4, 6.1, "rel-head", 16);
bullets(s, ["Two Availability Zones for the ALB, the gateway instances and the EKS nodes",
  "ALB health checks; Auto Scaling replaces failed instances",
  "Kubernetes: startup / readiness / liveness probes, pods spread over AZs, PodDisruptionBudget",
  "S3 versioning and lifecycle rules; CloudFormation rolls back failed changes"],
  6.55, 1.85, 6.15, 2.3, 12.5, "rel-bullets");
heading(s, "Monitoring and logging (Amazon CloudWatch)", 6.55, 4.25, 6.1, "mon-head", 16);
bullets(s, ["Logs: pipeline, gateway, bootstrap, Fargate, Lambda, EKS control plane",
  "Custom metrics: requests, hits, LLM calls, latency, money saved",
  "Dashboard + 3 alarms → SNS (unhealthy targets, p90 latency, 5xx)",
  "Lambda + EventBridge stop the idle worker to save cost"],
  6.55, 4.7, 6.15, 2.15, 12.5, "mon-bullets");
notes(s, "Eslam", "Reliability comes from two AZs, health checks and self-healing (Auto Scaling, Kubernetes probes). Monitoring: every component logs to CloudWatch, the gateway publishes its own metrics, and three alarms notify through SNS.");

// =========================== 11 · Experimental setup and metrics ===============================
pres.addSection({ title: "Results" });
s = content("Results", 14, "Experimental setup and evaluation metrics", "11 · Experimental setup, metrics, results and baseline comparison (1/3)");
table(s, ["Experiment", "Setup (all on AWS)", "Output"], [
  ["E1 Threshold sweep", `${num(dd.tune_pairs)} tune + ${num(dd.test_pairs)} test pairs; τ 0.50–0.99; 3 embedding models`, "τ*, hit and wrong-answer rates"],
  ["E2 Eviction", `${num(dd.stream_requests)}-request workload; 250–4,000 entries; LRU / LFU / FIFO`, "Hit rate vs capacity"],
  ["E3 Live latency", `${D.live_pairs} test pairs through the ALB with real ${D.llm} calls`, "p50 / p95, tokens, cost"],
  ["E4 Load test (EC2)", `${D.load.concurrency} clients × ${D.load.minutes.toFixed(0)} min through the ALB`, "Throughput, instances"],
  ["E5 Load test (EKS)", K ? `${K.clients} clients × ${K.minutes.toFixed(0)} min through ALB :8081` : "—", "Pods (HPA)"],
], 0.6, 1.4, [1.95, 3.95, 1.9], 12.5, "setup-table", 0.55);
card(s, 0.6, 4.85, 7.8, 1.95, "metrics-card");
s.addText([
  { text: "Metrics  ", options: { bold: true, color: C.text2 } },
  { text: "hit rate (= LLM calls avoided), wrong-answer rate, hit precision, LLM cost per 100k requests (measured tokens × Bedrock price), latency p50/p95, throughput, instances / pods.", options: { breakLine: true } },
  { text: "Baselines  ", options: { bold: true, color: C.text2 } },
  { text: "no cache, exact-match cache, GPTCache-style τ = 0.70 (+ two ablations).", options: { breakLine: true } },
  { text: "Environment  ", options: { bold: true, color: C.text2 } },
  { text: `EC2 ${D.aws.instance_type} in ${D.aws.availability_zone || "eu-north-1a"}, CPU only; seed 42; τ chosen on tune data, reported on test data.` },
], { x: 0.8, y: 4.95, w: 7.4, h: 1.8, fontSize: 12.5, color: C.text1, valign: "top", margin: 0, paraSpaceAfter: 4,
  isTextBox: true, objectName: "metrics-text" });
const lab = D.sweep.minilm.t.map((t) => (Math.round(t * 100) % 10 === 0 ? t.toFixed(1) : ""));
const series = (key) => Object.keys(D.sweep).map((k) => ({ name: D.labels[k], labels: lab, values: D.sweep[k][key] }));
s.addChart(pres.charts.LINE, series("err"), chartBase({ x: 8.6, y: 1.4, w: 4.1, h: 5.4, title: "E1: wrong answers vs τ (test)",
  chartColors: [HEX.accent4, HEX.accent5, HEX.accent2], lineSize: 2, lineDataSymbol: "none", valAxisLabelFormatCode: "0%",
  showLegend: true, legendPos: "b", legendFontSize: 9.5, objectName: "sweep-err" }));
notes(s, "Mazen", "Five experiments, all executed on AWS. The threshold is always chosen on the tune split and reported on the test split, so the result is not tuned on the data it is measured on.");

// =========================== 11 · Results vs baseline ===============================
s = content("Results", 15, "Results: proposed cache vs baselines", "11 · Experimental setup, metrics, results and baseline comparison (2/3)");
const SHORT = { "No cache": "No cache", "Exact match": "Exact", "GPTCache-style τ=0.70": "GPTCache 0.70",
  "Calibration only": "Calibration", "Fine-tune only": "Fine-tune", "Proposed": "Proposed" };
const names = D.methods.map((x) => SHORT[x.name] || x.name);
const barColors = names.map((n) => (n === "Proposed" ? HEX.accent2 : (n === "Calibration" || n === "Fine-tune") ? HEX.accent3 : HEX.accent4));
s.addText(`GPTCache-style τ = 0.70 answers ${pct(G.hit, 0)} from the cache, but ${pct(G.err, 0)} of all answers are wrong. ` +
  `The proposed cache serves ${pct(P.hit)} with ${pct(P.err, 2)} wrong answers (precision ${pct(P.prec, 0)}).`,
  { x: 0.6, y: 1.35, w: 12.1, h: 0.55, fontSize: 15, color: C.text1, margin: 0, isTextBox: true, objectName: "results-takeaway" });
s.addChart(pres.charts.BAR, [{ name: "hit rate", labels: names, values: D.methods.map((x) => x.hit) }],
  chartBase({ x: 0.6, y: 1.95, w: 6.0, h: 4.9, barDir: "col", title: `Requests answered from the cache (${num(dd.test_pairs)} test requests)`,
    chartColors: barColors, showValue: true, dataLabelPosition: "outEnd", dataLabelFormatCode: "0.0%",
    valAxisLabelFormatCode: "0%", showLegend: false, barGapWidthPct: 60, objectName: "hit-chart" }));
s.addChart(pres.charts.BAR, [{ name: "wrong answers", labels: names, values: D.methods.map((x) => x.err) }],
  chartBase({ x: 6.75, y: 1.95, w: 6.0, h: 4.9, barDir: "col", title: "Wrong answers served (share of all requests)",
    chartColors: barColors, showValue: true, dataLabelPosition: "outEnd", dataLabelFormatCode: "0.00%",
    valAxisLabelFormatCode: "0%", showLegend: false, barGapWidthPct: 60, objectName: "err-chart" }));
notes(s, "Mazen", `Main comparison on the held-out test split. The GPTCache-style threshold looks good on hits but ${pct(G.err, 1)} of its answers are wrong. The proposed cache stays near the ${pct(D.eps, 0)} budget. Blue bars are the two ablations.`);

// =========================== 11 · Cost, latency, eviction ===============================
s = content("Results", 16, "Lower cost, faster answers, best eviction policy", "11 · Experimental setup, metrics, results and baseline comparison (3/3)");
stat(s, 0.6, 1.4, 3.3, 1.7, pct(P.red), `less LLM spend than no cache (${D.llm})`, "stat-red", C.accent2, 32);
stat(s, 0.6, 3.25, 3.3, 1.7, usd(P.cost), `per 100k requests (no cache: ${usd(D.no_cache_cost)})`, "stat-cost100k", C.accent1, 32);
stat(s, 0.6, 5.1, 3.3, 1.7, `${speedup}×`, "faster median answer on a cache hit", "stat-speed", C.accent1, 32);
s.addChart(pres.charts.BAR, [{ name: "median", labels: ["Cache hit", "Cache miss", "No cache"],
  values: [L.semantic_hit.p50, L.semantic_miss.p50, L.no_cache_llm.p50] }],
  chartBase({ x: 4.1, y: 1.4, w: 4.25, h: 5.4, barDir: "col", title: "E3: median latency through the ALB (ms)",
    chartColors: [HEX.accent1, HEX.accent4, HEX.accent4], showValue: true, dataLabelPosition: "outEnd", dataLabelFormatCode: "#,##0",
    valAxisLabelFormatCode: "#,##0", showLegend: false, barGapWidthPct: 60, objectName: "latency-chart" }));
const caps = D.eviction.lru.map((r) => r[0].toLocaleString("en-US"));
s.addChart(pres.charts.LINE, ["lru", "lfu", "fifo"].map((p) => ({ name: p.toUpperCase(), labels: caps, values: D.eviction[p].map((r) => r[1]) })),
  chartBase({ x: 8.5, y: 1.4, w: 4.2, h: 5.4, title: "E2: hit rate by cache size",
    chartColors: [HEX.accent4, HEX.accent2, HEX.accent5], lineSize: 2, lineDataSymbol: "circle", lineDataSymbolSize: 7,
    valAxisLabelFormatCode: "0%", showLegend: true, legendPos: "b", legendFontSize: 10.5, objectName: "eviction-chart" }));
notes(s, "Mazen", `Cost uses measured tokens (${D.tokens.prompt_mean.toFixed(0)} in / ${D.tokens.completion_mean.toFixed(0)} out per call) and the Bedrock price. A hit takes ${ms(L.semantic_hit.p50)} against ${ms(L.no_cache_llm.p50)} for an LLM call. For a small cache LFU wins because popular questions repeat.`);

// =========================== 12 · Discussion, limitations, future work ===============================
pres.addSection({ title: "Wrap-up" });
s = content("Wrap-up", 17, "Discussion, limitations and future work", "12 · Discussion, limitations and future work");
const wrap = [
  ["Discussion", [`A fixed τ = 0.70 answers ${pct(G.hit)} from the cache, but only ${pct(D.oracle_test)} of test requests have an equivalent cached question, so many of its hits must be wrong`,
    `The error budget transfers: ${pct(P.err, 2)} wrong on test vs the ${pct(D.eps, 0)} target`,
    "Fine-tuning on EC2 adds hits inside the same budget",
    "Cache hits remove almost all LLM latency"]],
  ["Limitations", ["Budget estimated on one tune split, not a guarantee", "Noisy QQP duplicate labels",
    "Synthetic popularity in the eviction workload", "Free plan: 2 vCPU, no GPU, one epoch", "Demo endpoint on HTTP"]],
  ["Future work", ["Per-prompt thresholds with a guarantee (vCache [5])", "Shared cache for all instances (ElastiCache)",
    "TLS on the ALB (ACM) and real user traffic", "Larger training set, GPU fine-tuning"]],
];
wrap.forEach(([h, items], i) => {
  const x = 0.6 + i * 4.1;
  card(s, x, 1.45, 3.95, 5.35, `wrap-${i}`, i === 0 ? "E3F2F3" : undefined);
  heading(s, h, x + 0.2, 1.58, 3.55, `wrap-head-${i}`, 18);
  bullets(s, items, x + 0.2, 2.1, 3.6, 4.6, 16, `wrap-bullets-${i}`);
});
notes(s, "Mazen", "What the results mean, where they are weak, and what we would do next.");

// =========================== 13 · Team roles ===============================
s = content("Wrap-up", 18, "Team roles and individual contributions", "13 · Team roles and individual contributions");
const present = { "220345": "Slides 1, 7–13, 19–20 · live demo", "222047": "Slides 2–6, 14–17" };
table(s, ["Member", "ID", "Role and individual contributions", "Presents"], D.meta.team.map((t) => [
  { text: t.name, options: { bold: true } }, t.id, t.role, present[t.id] || "—"]),
  0.6, 1.5, [2.3, 1.2, 6.2, 2.4], 14, "team-table", [0.45, 1.3, 1.3]);
card(s, 0.6, 4.9, 12.1, 1.9, "team-card");
s.addText([
  { text: "Shared work  ", options: { bold: true, color: C.text2 } },
  { text: "one Git repository and one AWS account; every result in the report comes from the same pipeline run on AWS. Both members can answer questions about every part of the project.", options: {} },
], { x: 0.85, y: 5.0, w: 11.6, h: 1.7, fontSize: 15, color: C.text1, valign: "middle", margin: 0, isTextBox: true, objectName: "team-text" });
notes(s, "Both", "Each member states their own part in one sentence.");

// =========================== 14 · Conclusion ===============================
s = pres.addSlide({ masterName: "DARK_TITLE", sectionTitle: "Wrap-up" });
s.addText("14 · Conclusion", { x: 0.8, y: 0.6, w: 9, h: 0.35, fontSize: 13, bold: true, color: C.accent2, margin: 0,
  isTextBox: true, objectName: "kicker-19" });
s.addText("A fine-tuned, error-budgeted semantic cache on AWS", { placeholder: "title" });
s.addText([
  { text: `${pct(P.hit)} of requests served from the cache with ${pct(P.err, 2)} wrong answers (GPTCache-style: ${pct(G.hit)} / ${pct(G.err, 2)})`, options: { bullet: true, breakLine: true } },
  { text: `${pct(P.red)} lower LLM cost; cache hits ${speedup}× faster than an LLM call`, options: { bullet: true, breakLine: true } },
  { text: "Data, training, experiments and serving on AWS: EC2, S3, Bedrock, ALB + Auto Scaling, Docker on ECS Fargate and Kubernetes on EKS, all from CloudFormation", options: { bullet: true, breakLine: true } },
  { text: "Questions?", options: { bold: true } },
], { placeholder: "body" });
notes(s, "Eslam", "Three take-aways, then questions (5 minutes).");

// =========================== 15 · References ===============================
s = content("Wrap-up", 20, "References", "15 · References");
s.addText(D.refs.map((r, i) => ({ text: `[${i + 1}]  ${r}`, options: { breakLine: i < D.refs.length - 1, paraSpaceAfter: 5 } })),
  { x: 0.6, y: 1.4, w: 12.1, h: 5.45, fontSize: 13, color: C.text1, valign: "top", margin: 0, isTextBox: true, objectName: "refs" });
notes(s, "Eslam", "Same references as the report.");

(async () => {
  await pres.writeFile({ fileName: OUT });
  await applyTheme(OUT, THEME);
  console.log("[slides] wrote " + OUT);
})().catch((e) => { console.error(e); process.exit(1); });

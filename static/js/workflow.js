/* 实时工作流图谱：参考谣言识别器 workflow.js / workflow-export.js 的树状图谱方案，
   移植到 NanoBanana3 工作台的任务 SSE（stage / done / error 事件 + 历史重放）。
   无 vendor 依赖；轻量 markdown（标题/粗体/代码/列表/链接）。 */

const STAGE_META = {
  provider: { label: "Provider 调用", icon: "☁" },
  matting: { label: "抠图 / 透明", icon: "✂" },
  segment: { label: "分割", icon: "⬡" },
  detect: { label: "目标检测", icon: "◎" },
  depth: { label: "稠密感知（深度/法线/实例）", icon: "≋" },
  background: { label: "背景补全", icon: "▦" },
  vectorize: { label: "SVG 矢量化", icon: "✎" },
  generate: { label: "生成图像", icon: "✦" },
  compose: { label: "组装合成", icon: "⚗" },
  save: { label: "保存产物", icon: "💾" },
  plan: { label: "分镜规划", icon: "🗒" },
};

const state = {
  nodes: new Map(),
  roots: [],
  pan: { x: 0, y: 0, scale: 1 },
  taskId: new URLSearchParams(location.search).get("task") || "",
  status: "connecting",
};

/* ---------- 节点树 ---------- */
function ensureNode(id, opts = {}) {
  if (!state.nodes.has(id)) {
    const n = {
      id, label: opts.label || id, parent: opts.parent || null,
      children: [], logs: [], content: "",
      status: opts.status || "pending", progress: null, info: "",
    };
    state.nodes.set(id, n);
    if (n.parent && state.nodes.has(n.parent)) {
      state.nodes.get(n.parent).children.push(id);
    } else {
      state.roots.push(id);
    }
  }
  return state.nodes.get(id);
}

function ensureStage(slug) {
  const meta = STAGE_META[slug] || { label: slug };
  const n = ensureNode(slug, { label: meta.label + (meta.icon ? " " + meta.icon : "") });
  if (n.status === "pending") n.status = "running";
  return n;
}

function nodeLog(id, msg) {
  const n = state.nodes.get(id);
  if (!n) return;
  n.logs.push(msg);
  if (n.logs.length > 60) n.logs.shift();
}

function markAllDone() {
  for (const n of state.nodes.values()) {
    if (["running", "streaming", "pending"].includes(n.status)) n.status = "done";
  }
}

/* ---------- SSE 事件 → 树状态 ---------- */
function applyEvent(ev) {
  const { event, data } = ev;
  if (event === "stage") {
    const n = ensureStage(data.stage || "provider");
    n.status = "running";
    if (typeof data.progress === "number") n.progress = data.progress;
    if (data.message) {
      const m = String(data.message);
      // 「中文步骤名：详情」→ 把中文步骤名提为节点标题（slug 直译不可读）
      const labelMatch = m.match(/^([^：:]{2,24})：/);
      if (labelMatch && !/^(Provider|BiRefNet|SAM|GroundingDINO|LaMa|Unlimited-SVG)/.test(labelMatch[1])) {
        n.label = `${STAGE_META[data.stage]?.label || data.stage} · ${labelMatch[1]}`;
      }
      routeMessage(n, m);
    }
  } else if (event === "done") {
    markAllDone();
    const fin = ensureNode("__done", { label: "✅ 任务完成", status: "done" });
    fin.status = "done";
    state.status = "done";
  } else if (event === "error") {
    markAllDone();
    const n = ensureNode("__error", { label: "❌ 任务失败", status: "failed" });
    n.status = "failed";
    nodeLog("__error", `[${data.code || "error"}] ${data.message || ""}`);
    state.status = "failed";
  } else if (event === "cancelled") {
    state.status = "cancelled";
    const n = ensureNode("__cancelled", { label: "■ 已取消", status: "failed" });
    n.status = "failed";
  }
}

function routeMessage(node, msg) {
  nodeLog(node.id, msg);
  // 按消息内容派生子节点（参考谣言识别器 routeLog 的通道节点思路）
  const mk = (slugSuffix, label, done) => {
    const child = ensureNode(`${node.id}-${slugSuffix}`, { label, parent: node.id });
    child.status = done ? "done" : "running";
    child.logs.push(msg);
    return child;
  };
  if (/BiRefNet|抠图/.test(msg)) return void mk("birefnet", "BiRefNet 推理", /完成|保存/.test(msg));
  if (/GroundingDINO|检测目标/.test(msg)) return void mk("dino", "GroundingDINO 检测", /完成/.test(msg));
  if (/SAM|分割 \S+/.test(msg)) return void mk("sam", "SAM 分割", /完成|保存/.test(msg));
  if (/Provider 参考图试穿|Provider 生图|Provider 编辑/.test(msg)) return void mk("api", "API 请求", /完成|保存/.test(msg));
  if (/LaMa|被遮挡背景/.test(msg)) return void mk("lama", "LaMa 补全", /完成|保存/.test(msg));
  if (/Unlimited-SVG|矢量/.test(msg)) return void mk("usvg", "Unlimited-SVG Q4", /完成|保存/.test(msg));
  if (/深度|法线|实例/.test(msg)) return void mk("perceive", "感知推理", /保存|完成/.test(msg));
  if (/保存/.test(msg)) return void mk("save", "写入产物", true);
  if (/场景 \d+\/\d+/.test(msg)) return void mk("scene", "逐场景生成", /保存/.test(msg));
}

/* ---------- 轻量 markdown（标题/粗体/行内代码/链接/换行） ---------- */
function esc(s) {
  return String(s || "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
function md(text) {
  let html = esc(String(text || ""));
  html = html.replace(/^### (.+)$/gm, "<h4>$1</h4>");
  html = html.replace(/^## (.+)$/gm, "<h3>$1</h3>");
  html = html.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
  html = html.replace(/`([^`]+)`/g, "<code>$1</code>");
  html = html.replace(/(https?:\/\/[^\s<)]+)/g, '<a href="$1" target="_blank" rel="noopener noreferrer">$1</a>');
  return html.replace(/\n/g, "<br>");
}

/* ---------- 渲染 ---------- */
function statusClass(n) {
  return ["done", "running", "streaming", "failed"].includes(n.status) ? n.status : "pending";
}
function statusText(n) {
  return { done: "完成", running: "进行中", streaming: "流式输出", failed: "失败", pending: "待执行" }[statusClass(n)];
}

function renderNode(id, collapsedSet) {
  const n = state.nodes.get(id);
  if (!n) return "";
  const cls = statusClass(n);
  const hasChildren = n.children.length > 0;
  const collapsed = collapsedSet.has(id);
  const hiddenKids = hasChildren ? n.children.length + countDescendants(n) : 0;
  const progress = n.progress != null ? `<div class="wf-progress"><div class="wf-bar" style="width:${Math.round(n.progress * 100)}%"></div></div>` : "";
  const logs = n.logs.length
    ? `<div class="wf-logs">${n.logs.map((l) => `<span class="wf-log-line">${esc(l)}</span>`).join("")}</div>`
    : "";
  const content = n.content
    ? `<div class="wf-stream">${md(n.content)}</div>`
    : "";
  const kids = hasChildren && !collapsed ? `<div class="wf-children">${n.children.map((cid) => renderNode(cid, collapsedSet)).join("")}</div>` : "";
  const toggle = hasChildren
    ? `<button class="wf-toggle" data-wf-toggle="${esc(id)}">${collapsed ? `展开 (${hiddenKids})` : "折叠"}</button>`
    : "";
  const badge = `<span class="wf-badge">${esc(statusText(n))}</span>`;
  return `<div class="wf-node ${cls}" data-node="${esc(id)}">
    <div class="wf-node-head"><span class="wf-label">${esc(n.label)}</span>${n.info ? `<span class="wf-count">${esc(n.info)}</span>` : ""}${badge}${toggle}</div>
    ${progress}${logs}${content}${kids}
  </div>`;
}

function countDescendants(n) {
  let c = 0;
  for (const cid of n.children) {
    const k = state.nodes.get(cid);
    if (k) c += 1 + countDescendants(k);
  }
  return c;
}

const collapsed = new Set();
function render() {
  const canvas = document.getElementById("wf-canvas");
  if (!state.nodes.size) {
    canvas.innerHTML = '<div class="wf-empty" id="wf-empty">等待第一个阶段事件…</div>';
    return;
  }
  canvas.innerHTML = `<div class="wf-tree">${state.roots.map((id) => renderNode(id, collapsed)).join("")}</div>`;
  const st = document.getElementById("wf-task-status");
  st.textContent = { connecting: "连接中…", running: "进行中", done: "已完成", failed: "失败", cancelled: "已取消" }[state.status] || state.status;
  st.className = `wf-status ${state.status}`;
  canvas.style.transform = canvasTransform();
}

function canvasTransform() {
  return `translate(${state.pan.x}px, ${state.pan.y}px) scale(${state.pan.scale})`;
}

/* ---------- 交互：平移/缩放/折叠/导出 ---------- */
function bindViewport() {
  const container = document.getElementById("wf-viewport");
  const pointers = new Map();
  let pinch0 = null;
  let drag = null;
  const clampScale = (s) => Math.min(2.5, Math.max(0.3, s));
  const zoomAt = (px, py, factor) => {
    const s0 = state.pan.scale;
    const s1 = clampScale(s0 * factor);
    if (s1 === s0) return;
    state.pan.x = px - ((px - state.pan.x) / s0) * s1;
    state.pan.y = py - ((py - state.pan.y) / s0) * s1;
    state.pan.scale = s1;
    render();
  };
  container.addEventListener("pointerdown", (e) => {
    if (e.target.closest(".wf-logs, .wf-stream")) return;
    pointers.set(e.pointerId, { x: e.clientX, y: e.clientY });
    if (pointers.size === 2) {
      const [a, b] = [...pointers.values()];
      pinch0 = { dist: Math.hypot(a.x - b.x, a.y - b.y), midX: (a.x + b.x) / 2, midY: (a.y + b.y) / 2, scale: state.pan.scale, panX: state.pan.x, panY: state.pan.y };
      drag = null;
    } else if (e.button === 0) {
      drag = { sx: e.clientX, sy: e.clientY, px: state.pan.x, py: state.pan.y, moved: false };
      container.classList.add("grabbing");
    }
  });
  container.addEventListener("pointermove", (e) => {
    if (!pointers.has(e.pointerId)) return;
    pointers.set(e.pointerId, { x: e.clientX, y: e.clientY });
    if (pointers.size >= 2 && pinch0) {
      const [a, b] = [...pointers.values()];
      const dist = Math.hypot(a.x - b.x, a.y - b.y);
      const mx = (a.x + b.x) / 2 - container.getBoundingClientRect().left;
      const my = (a.y + b.y) / 2 - container.getBoundingClientRect().top;
      state.pan.x = mx - ((pinch0.midX - pinch0.panX) / pinch0.scale) * state.pan.scale;
      state.pan.y = my - ((pinch0.midY - pinch0.panY) / pinch0.scale) * state.pan.scale;
      state.pan.scale = Math.min(2.5, Math.max(0.3, pinch0.scale * (dist / Math.max(pinch0.dist, 1))));
      render();
      return;
    }
    if (!drag) return;
    const dx = e.clientX - drag.sx, dy = e.clientY - drag.sy;
    if (Math.abs(dx) + Math.abs(dy) > 4) drag.moved = true;
    if (drag.moved) {
      state.pan.x = drag.px + dx;
      state.pan.y = drag.py + dy;
      render();
    }
  });
  const endPointer = (e) => {
    pointers.delete(e.pointerId);
    if (pointers.size < 2) pinch0 = null;
    if (pointers.size === 0) {
      drag = null;
      container.classList.remove("grabbing");
    }
  };
  container.addEventListener("pointerup", endPointer);
  container.addEventListener("pointercancel", endPointer);
  container.addEventListener("wheel", (e) => {
    e.preventDefault();
    const rect = container.getBoundingClientRect();
    zoomAt(e.clientX - rect.left, e.clientY - rect.top, e.deltaY < 0 ? 1.12 : 0.89);
  }, { passive: false });

  document.getElementById("wf-collapse").addEventListener("click", () => {
    collapsed.clear();
    for (const n of state.nodes.values()) if (n.children.length) collapsed.add(n.id);
    render();
  });
  document.getElementById("wf-expand").addEventListener("click", () => { collapsed.clear(); render(); });
  document.getElementById("wf-export").addEventListener("click", exportHtml);
  document.getElementById("wf-canvas").addEventListener("click", (e) => {
    const btn = e.target.closest("[data-wf-toggle]");
    if (!btn) return;
    const id = btn.getAttribute("data-wf-toggle");
    if (collapsed.has(id)) collapsed.delete(id);
    else collapsed.add(id);
    render();
  });
}

/* ---------- 自包含导出（内联 CSS + 当前图谱快照） ---------- */
async function exportHtml() {
  const css = await fetch("/css/workflow.css").then((r) => r.text());
  const tree = document.getElementById("wf-canvas").innerHTML;
  const html = `<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="UTF-8"><title>工作流图谱导出 · 任务 ${esc(state.taskId)}</title>
<style>${css}</style></head>
<body data-theme="light">
<div class="wf-topbar"><span class="wf-title">实时工作流图谱（导出快照）</span><span class="wf-meta">task: ${esc(state.taskId)} · ${new Date().toLocaleString()}</span></div>
<div class="wf-viewport"><div class="wf-canvas"><div class="wf-tree">${tree}</div></div></div>
</body></html>`;
  const blob = new Blob([html], { type: "text/html" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = `workflow-${state.taskId || "unknown"}.html`;
  a.click();
  URL.revokeObjectURL(a.href);
}

/* ---------- 连接 ---------- */
async function fetchTaskInfo() {
  if (!state.taskId) return null;
  try {
    const r = await fetch(`/api/v1/tasks/${state.taskId}`, { credentials: "same-origin" });
    if (!r.ok) return null;
    return await r.json();
  } catch (e) {
    return null;
  }
}

async function main() {
  bindViewport();
  render();
  const meta = document.getElementById("wf-task-meta");
  meta.textContent = `task: ${state.taskId || "（未指定）"}`;
  if (!state.taskId) {
    document.getElementById("wf-empty").textContent = "缺少 ?task=<task_id> 参数。请从工作台的结果卡片打开。";
    document.getElementById("wf-task-status").textContent = "无任务";
    return;
  }
  const info = await fetchTaskInfo();
  if (info === null) {
    document.getElementById("wf-empty").textContent = "无法读取任务（可能未登录或任务已过期）。请先打开工作台首页完成会话握手，再从结果卡片进入本页。";
    document.getElementById("wf-task-status").textContent = "不可访问";
    return;
  }
  if (info.prompt) meta.textContent += ` · ${String(info.prompt).slice(0, 60)}`;
  if (info.kind) meta.textContent += ` · ${info.kind}`;
  if (["done", "failed", "cancelled"].includes(info.status)) state.status = info.status;

  const es = new EventSource(`/api/v1/tasks/${state.taskId}/events`);
  es.addEventListener("stage", (e) => { applyEvent({ event: "stage", data: JSON.parse(e.data) }); render(); });
  es.addEventListener("done", (e) => { applyEvent({ event: "done", data: JSON.parse(e.data) }); render(); es.close(); });
  es.addEventListener("error", (e) => {
    if (e.data) { applyEvent({ event: "error", data: JSON.parse(e.data) }); render(); }
    es.close();
  });
  es.addEventListener("cancelled", () => { applyEvent({ event: "cancelled", data: {} }); render(); es.close(); });
  es.onerror = () => {
    if (state.status === "done" || state.status === "failed" || state.status === "cancelled") es.close();
  };
}

main();

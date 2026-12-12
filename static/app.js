/* 复刻NanoBanana3核心功能工作台 — unified conversational workbench.
   One canvas/conversation, one composer, tools as drawers. */

(function () {
  "use strict";

  var state = { csrf: "", config: null, health: null, pending: null, historySessionId: "", restoring: false };
  var drawer = {
    mode: null, dataUrl: "", display: null, ctx: null, off: null, offCtx: null,
    drawing: false, last: null, brush: 40, tool: "brush", has: false
  };
  var $ = function (sel, root) { return (root || document).querySelector(sel); };
  var $$ = function (sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); };

  function sleep(ms) { return new Promise(function (resolve) { setTimeout(resolve, ms); }); }

  async function restoreSavedSession() {
    var saved = "";
    try { saved = localStorage.getItem("nb_history_session") || ""; } catch (e) { /* ignore */ }
    if (!saved || !/^[0-9a-f]{32}$/.test(saved)) { state.historySessionId = ""; return; }
    try {
      var session = await api("/api/v1/history/" + saved);
      state.historySessionId = saved;
      if (session.messages && session.messages.length) {
        await openHistorySession(saved);
      }
    } catch (error) {
      state.historySessionId = "";
      try { localStorage.removeItem("nb_history_session"); } catch (e) { /* ignore */ }
    }
  }

  async function ensureSession() {
    if (state.historySessionId) return state.historySessionId;
    var data = await api("/api/v1/history", { method: "POST", body: JSON.stringify({}) });
    state.historySessionId = data.id;
    try { localStorage.setItem("nb_history_session", data.id); } catch (e) { /* ignore */ }
    return data.id;
  }

  function persistMessage(role, text, attachments, outputs) {
    if (state.restoring) return;
    ensureSession().then(function (sessionId) {
      return api("/api/v1/history/" + sessionId + "/messages", {
        method: "POST",
        body: JSON.stringify({
          role: role,
          text: text || "",
          attachments: attachments || [],
          outputs: outputs || []
        })
      });
    }).catch(function () { /* history must not break the main flow */ });
  }

  function clearChat() {
    var messages = $("#messages");
    if (messages) messages.innerHTML = "";
    var hero = $("#hero");
    if (hero) hero.classList.remove("hidden");
    closeDrawer();
  }

  async function newChat() {
    state.historySessionId = "";
    try { localStorage.removeItem("nb_history_session"); } catch (e) { /* ignore */ }
    state.pending = null;
    clearPending();
    clearChat();
    closeHistory();
    toast("已新建对话");
  }

  function historyDate(value) {
    try { return new Date(value * 1000).toLocaleString(); } catch (e) { return ""; }
  }

  function renderHistoryList(sessions) {
    var root = $("#history-list");
    if (!root) return;
    root.innerHTML = "";
    if (!sessions.length) {
      var empty = document.createElement("p");
      empty.className = "history-empty";
      empty.textContent = "还没有历史记录。发一条消息就会自动保存。";
      root.appendChild(empty);
      return;
    }
    sessions.forEach(function (session) {
      var item = document.createElement("div");
      item.className = "history-item" + (session.id === state.historySessionId ? " active" : "");
      item.dataset.id = session.id;
      var body = document.createElement("div");
      body.className = "history-item-body";
      var title = document.createElement("div");
      title.className = "history-item-title";
      title.textContent = session.title || "新对话";
      var meta = document.createElement("div");
      meta.className = "history-item-meta";
      meta.textContent = historyDate(session.updated_at) + " · " + (session.message_count || 0) + " 条";
      var preview = document.createElement("div");
      preview.className = "history-item-preview";
      preview.textContent = session.preview || "（无文本）";
      body.appendChild(title);
      body.appendChild(meta);
      body.appendChild(preview);
      var remove = document.createElement("button");
      remove.className = "history-item-delete";
      remove.type = "button";
      remove.title = "删除这条历史";
      remove.textContent = "×";
      remove.addEventListener("click", function (event) {
        event.stopPropagation();
        deleteHistorySession(session.id);
      });
      item.appendChild(body);
      item.appendChild(remove);
      item.addEventListener("click", function () { openHistorySession(session.id); });
      root.appendChild(item);
    });
  }

  async function refreshHistory() {
    try {
      var data = await api("/api/v1/history");
      renderHistoryList((data && data.sessions) || []);
    } catch (error) {
      var root = $("#history-list");
      if (root) root.textContent = "历史加载失败：" + error.message;
    }
  }

  function openHistory() {
    var panel = $("#history-panel");
    if (!panel) return;
    panel.classList.remove("hidden");
    document.body.classList.add("history-open");
    refreshHistory();
  }

  function closeHistory() {
    var panel = $("#history-panel");
    if (!panel) return;
    panel.classList.add("hidden");
    document.body.classList.remove("history-open");
  }

  async function openHistorySession(sessionId) {
    try {
      var session = await api("/api/v1/history/" + sessionId);
      state.historySessionId = sessionId;
      try { localStorage.setItem("nb_history_session", sessionId); } catch (e) { /* ignore */ }
      state.restoring = true;
      clearChat();
      (session.messages || []).forEach(function (message) {
        if (message.role === "user") {
          var attachment = (message.attachments || [])[0];
          addUser(message.text || "", attachment && attachment.url ? attachment.url : "");
        } else if (message.role === "assistant") {
          var msg = addAssistant(message.text || "完成");
          if (message.outputs && message.outputs.length) {
            renderResult(msg, { outputs: message.outputs }, { label: message.text || "完成", extraImages: true });
          }
        } else if (message.role === "system" && message.text) {
          addSystem(message.text);
        }
      });
      state.restoring = false;
      closeHistory();
      scrollChat();
    } catch (error) {
      state.restoring = false;
      toast("历史会话加载失败：" + error.message, true);
    }
  }

  async function deleteHistorySession(sessionId) {
    try {
      await api("/api/v1/history/" + sessionId, { method: "DELETE" });
      if (sessionId === state.historySessionId) {
        await newChat();
      }
      refreshHistory();
    } catch (error) {
      toast("删除失败：" + error.message, true);
    }
  }

  async function undoLastTurn() {
    if (!state.historySessionId) { toast("当前没有可撤销的会话", true); return; }
    if (!window.confirm("撤销上一轮？最后一条用户消息及其后的生成结果会从历史中删除。")) return;
    var sessionId = state.historySessionId;
    try {
      var result = await api("/api/v1/history/" + sessionId + "/undo", {
        method: "POST",
        body: "{}"
      });
      if (!result || !result.deleted) { toast("没有可撤销的轮次", true); return; }
      var session = await api("/api/v1/history/" + sessionId);
      if (!session.messages || !session.messages.length) {
        state.historySessionId = "";
        try { localStorage.removeItem("nb_history_session"); } catch (e) { /* ignore */ }
        clearChat();
        closeHistory();
        toast("已撤销上一轮，会话已空");
      } else {
        await openHistorySession(sessionId);
        toast("已撤销上一轮");
      }
      refreshHistory();
    } catch (error) {
      toast("撤销失败：" + error.message, true);
    }
  }


  function toast(message, isError) {
    var el = $("#toast");
    if (!el) return;
    el.textContent = message;
    el.classList.toggle("error", !!isError);
    el.classList.remove("hidden");
    clearTimeout(el._timer);
    el._timer = setTimeout(function () { el.classList.add("hidden"); }, 4200);
  }

  async function api(path, options) {
    options = options || {};
    var headers = Object.assign({}, options.headers || {});
    if (options.body && !(options.body instanceof FormData)) headers["Content-Type"] = "application/json";
    var method = (options.method || "GET").toUpperCase();
    if (state.csrf && method !== "GET" && method !== "HEAD") headers["X-CSRF-Token"] = state.csrf;
    var response = await fetch(path, {
      credentials: "same-origin",
      cache: "no-store",
      mode: "same-origin",
      redirect: "error",
      ...options,
      headers: headers
    });
    var text = await response.text();
    var data = null;
    try { data = text ? JSON.parse(text) : null; } catch (e) { data = null; }
    if (!response.ok) {
      var message = (data && data.error && data.error.message) || (data && data.detail) || text || ("HTTP " + response.status);
      var error = new Error(message);
      error.status = response.status;
      error.code = data && data.error && data.error.code;
      throw error;
    }
    return data;
  }

  async function authStart() {
    try {
      var data = await api("/api/v1/auth/start", { method: "POST" });
      state.csrf = data.csrf_token;
      return true;
    } catch (error) {
      if (error.code === "reopen_page" || error.status === 401) {
        toast("请通过 http://127.0.0.1:8266 打开页面，刷新后重试。", true);
      } else {
        toast("认证失败：" + error.message, true);
      }
      return false;
    }
  }

  function setStatus(health) {
    var ready = !!(health && health.provider_ready);
    $("#status-pill").classList.toggle("ok", ready);
    $("#status-pill").title = ready ? "Provider 就绪" : "未配置 Provider";
    $("#version-chip").textContent = "v" + ((health && health.version) || "0.1.4");
    if (health && health.rate_limit) {
      var gate = health.rate_limit;
      $("#gate-chip").textContent = "并发 " + gate.max_concurrency + " · 每 " + gate.batch_size + " 次休息 " + gate.cooldown_seconds + "s";
    }
  }

  async function loadHealth() {
    try {
      state.health = await api("/api/health");
      setStatus(state.health);
    } catch (error) {
      setStatus(null);
    }
  }

  function firstProvider() {
    return (state.config && state.config.providers && state.config.providers[0]) || null;
  }

  async function loadConfig() {
    state.config = await api("/api/v1/config");
    var provider = firstProvider();
    var local = state.config.local || {};
    var rate = state.config.rate_limit || {};
    $("#f-base-url").value = provider ? provider.base_url || "" : "";
    $("#f-model").value = provider ? provider.model || "" : "";
    $("#f-text-model").value = provider ? provider.text_model || "" : "";
    $("#f-edit-style").value = provider ? provider.edit_style || "generations_extra_body" : "generations_extra_body";
    $("#f-key-file").value = provider ? provider.key_file || "" : "";
    var keyCount = provider ? (provider.key_count || (provider.api_keys || []).length) : 0;
    $("#f-api-keys").value = "";
    $("#f-api-keys").placeholder = keyCount ? "已配置 " + keyCount + " 个 Key；留空保持，输入新 Key 替换" : "sk-...";
    $("#f-proxy").value = provider ? provider.proxy || "" : "";
    $("#f-max-concurrency").value = provider ? provider.max_concurrency || 20 : 20;
    $("#f-tier").value = local.tier || "auto";
    $("#f-device").value = local.device || "auto";
    $("#f-source").value = local.download_source || "modelscope";
    $("#f-gate-concurrency").value = rate.max_concurrency || 20;
    $("#f-gate-batch").value = rate.batch_size || 20;
    $("#f-gate-cooldown").value = rate.cooldown_seconds || 60;
    setStatus(state.health || { provider_ready: !!(provider && (provider.api_keys || []).length) });
  }

  function renderKeys(payload) {
    var root = $("#key-list");
    if (!root) return;
    root.innerHTML = "";
    var providers = (payload && payload.providers) || {};
    var names = Object.keys(providers);
    if (!names.length) {
      var empty = document.createElement("p");
      empty.className = "hint";
      empty.textContent = "尚未加载 Key 池。保存 Provider 配置后刷新。";
      root.appendChild(empty);
      return;
    }
    names.forEach(function (name) {
      var keys = providers[name] || [];
      var head = document.createElement("div");
      head.className = "key-item";
      head.innerHTML = "<strong>" + name + "</strong><span>" + keys.length + " keys</span><span></span>";
      root.appendChild(head);
      keys.slice(0, 20).forEach(function (key) {
        var row = document.createElement("div");
        row.className = "key-item";
        var status = key.marked_broken ? "故障" : key.available ? "可用" : "冷却 " + Math.ceil(key.cooldown_remaining) + "s";
        row.innerHTML = "<span>" + key.masked + "</span><span>used " + key.total_used + "</span><span class='" + (key.available ? "ok" : "bad") + "'>" + status + "</span>";
        root.appendChild(row);
      });
      if (keys.length > 20) {
        var more = document.createElement("p");
        more.className = "hint";
        more.textContent = "仅显示前 20 个，共 " + keys.length + " 个。";
        root.appendChild(more);
      }
    });
  }

  async function loadKeys() {
    try { renderKeys(await api("/api/v1/keys")); } catch (error) { toast("Key 状态读取失败：" + error.message, true); }
  }

  async function openSettings() {
    $("#settings-modal").classList.remove("hidden");
    try { await loadConfig(); await loadKeys(); } catch (error) { toast("设置读取失败：" + error.message, true); }
  }

  function closeSettings() { $("#settings-modal").classList.add("hidden"); }

  function collectSettings() {
    var provider = firstProvider();
    var keys = $("#f-api-keys").value.split(/\r?\n/).map(function (x) { return x.trim(); }).filter(Boolean);
    var providers = [];
    if (provider || keys.length || $("#f-base-url").value.trim()) {
      providers.push({
        name: (provider && provider.name) || "agnes",
        base_url: $("#f-base-url").value.trim(),
        model: $("#f-model").value.trim(),
        text_model: $("#f-text-model").value.trim(),
        edit_style: $("#f-edit-style").value,
        key_file: $("#f-key-file").value.trim(),
        api_keys: keys,
        proxy: $("#f-proxy").value.trim(),
        max_concurrency: Number($("#f-max-concurrency").value || 20),
        capabilities: (provider && provider.capabilities) || {}
      });
    }
    return {
      providers: providers,
      local: { tier: $("#f-tier").value, device: $("#f-device").value, download_source: $("#f-source").value },
      rate_limit: {
        max_concurrency: Number($("#f-gate-concurrency").value || 20),
        batch_size: Number($("#f-gate-batch").value || 20),
        cooldown_seconds: Number($("#f-gate-cooldown").value || 60)
      }
    };
  }

  async function saveSettings() {
    var hint = $("#save-hint");
    hint.textContent = "";
    try {
      var data = await api("/api/v1/settings", { method: "POST", body: JSON.stringify(collectSettings()) });
      state.config = data.config;
      hint.textContent = "已保存并热生效。";
      toast("设置已保存");
      await loadHealth();
      await loadConfig();
      await loadKeys();
      setTimeout(function () { hint.textContent = ""; }, 2600);
    } catch (error) {
      hint.textContent = error.message;
      toast("保存失败：" + error.message, true);
    }
  }

  async function resetKeys() {
    if (!window.confirm("确认清零全部 Key 的冷却/故障标记？")) return;
    try {
      await api("/api/v1/keys/reset", { method: "POST", body: JSON.stringify({ confirm: true }) });
      toast("已清零冷却/故障标记");
      await loadKeys();
    } catch (error) { toast("重置失败：" + error.message, true); }
  }

  /* ---------- attachments（多图 + 缩略图） ---------- */
  function showAttachPreview() {
    var preview = $("#attach-preview");
    if (!preview) return;
    preview.innerHTML = "";
    (state.pendings || []).forEach(function (item, index) {
      var wrap = document.createElement("div");
      wrap.className = "attach-thumb";
      var img = document.createElement("img");
      img.src = item.dataUrl;
      img.title = item.name || "图片";
      var remove = document.createElement("button");
      remove.type = "button";
      remove.textContent = "×";
      remove.title = "移除";
      remove.addEventListener("click", function () {
        state.pendings.splice(index, 1);
        showAttachPreview();
      });
      wrap.appendChild(img);
      wrap.appendChild(remove);
      preview.appendChild(wrap);
    });
    preview.classList.toggle("hidden", !(state.pendings || []).length);
  }

  function addPending(dataUrl, name) {
    var image = new Image();
    image.onload = function () {
      state.pendings = state.pendings || [];
      if (state.pendings.length >= 3) { toast("最多 3 张输入图", true); return; }
      state.pendings.push({ dataUrl: dataUrl, base64: dataUrl.split(",")[1], width: image.naturalWidth, height: image.naturalHeight, name: name || "image.png" });
      state.pending = state.pendings[0];
      showAttachPreview();
    };
    image.src = dataUrl;
  }

  function clearPending() { state.pendings = []; state.pending = null; showAttachPreview(); }

  function setPendingFromFile(file) {
    if (!file) return;
    var reader = new FileReader();
    reader.onload = function () { addPending(reader.result, file.name); };
    reader.readAsDataURL(file);
  }

  function setPendingFromUrl(url) {
    fetch(url, { credentials: "same-origin" })
      .then(function (response) { if (!response.ok) throw new Error("读取结果图失败"); return response.blob(); })
      .then(function (blob) {
        var reader = new FileReader();
        reader.onload = function () { clearPending(); addPending(reader.result, "result.png"); toast("已设为底图，继续输入修改"); $("#prompt").focus(); };
        reader.readAsDataURL(blob);
      })
      .catch(function (error) { toast(error.message, true); });
  }

  /* ---------- chat ---------- */
  function scrollChat() {
    var chat = $("#chat-scroll");
    if (chat) chat.scrollTop = chat.scrollHeight;
  }

  function hideHero() { var hero = $("#hero"); if (hero) hero.classList.add("hidden"); }

  function addMessage(role) {
    var root = document.createElement("div");
    root.className = "msg msg-" + role;
    var label = document.createElement("div");
    label.className = "msg-label";
    label.textContent = role === "user" ? "你" : role === "assistant" ? "AI" : "系统";
    var bubble = document.createElement("div");
    bubble.className = "msg-bubble";
    root.appendChild(label);
    root.appendChild(bubble);
    $("#messages").appendChild(root);
    scrollChat();
    return { root: root, bubble: bubble };
  }

  function addUser(text, imageUrl) {
    hideHero();
    var msg = addMessage("user");
    if (text) msg.bubble.textContent = text;
    if (imageUrl) {
      var image = document.createElement("img");
      image.className = "msg-image";
      image.src = imageUrl;
      image.alt = "附件";
      image.addEventListener("click", function () { openImageFull(imageUrl); });
      msg.root.appendChild(image);
    }
    var attachments = [];
    if (imageUrl && imageUrl.length < 180000) attachments.push({ name: "附件", url: imageUrl });
    persistMessage("user", text || "", attachments, []);
    scrollChat();
  }

  function addAssistant(status) {
    hideHero();
    var msg = addMessage("assistant");
    msg.bubble.textContent = status || "处理中…";
    return msg;
  }

  function addSystem(text) {
    var msg = addMessage("system");
    msg.bubble.textContent = text;
  }

  function setStatusText(msg, text) { msg.bubble.textContent = text; scrollChat(); }

  function renderResult(msg, task, options) {
    options = options || {};
    var images = (task.outputs || []).filter(function (item) { return item.kind === "image"; });
    var output = null;
    if (options.preferred) {
      output = images.filter(function (item) { return item.name === options.preferred; })[0] || null;
    }
    output = output || images[0];
    if (!output) {
      msg.bubble.textContent = "完成，但没有可显示的图片。";
      return;
    }
    msg.bubble.innerHTML = "";
    var image = document.createElement("img");
    image.className = "msg-image" + (options.checker ? " checker" : "");
    image.src = output.url + "?t=" + Date.now();
    image.alt = options.alt || "结果";
    image.loading = "lazy";
    image.title = "点击查看原图";
    image.addEventListener("click", function () { openImageFull(output.url); });
    image.addEventListener("load", function () { scrollChat(); });
    msg.bubble.appendChild(image);
    if (options.previewNames && options.previewNames.length) {
      var previews = document.createElement("div");
      previews.className = "msg-preview-grid";
      var labels = { "depth_color.png": "深度热力图", "normals.png": "DSINE 法线", "depth_gray.png": "深度灰度", "instances.png": "实例分割" };
      options.previewNames.forEach(function (name) {
        var item = (task.outputs || []).filter(function (output) { return output.name === name; })[0];
        if (!item) return;
        var figure = document.createElement("figure");
        var thumb = document.createElement("img");
        thumb.src = item.url + "?t=" + Date.now();
        thumb.alt = labels[name] || name;
        thumb.loading = "lazy";
        var caption = document.createElement("figcaption");
        caption.textContent = labels[name] || name;
        figure.appendChild(thumb);
        figure.appendChild(caption);
        previews.appendChild(figure);
      });
      if (previews.children.length) msg.bubble.appendChild(previews);
    }
    var actions = document.createElement("div");
    actions.className = "msg-actions";
    var download = document.createElement("a");
    download.className = "btn-secondary btn-small";
    download.href = output.url;
    download.download = output.name || "result.png";
    download.textContent = "下载";
    actions.appendChild(download);
    if (options.viewer) {
      var viewerButton = document.createElement("button");
      viewerButton.className = "btn-secondary btn-small";
      viewerButton.textContent = "3D 预览";
      viewerButton.addEventListener("click", function () { openNormalViewer(options.viewer); });
      actions.appendChild(viewerButton);
    }
    var continueButton = document.createElement("button");
    continueButton.className = "btn-secondary btn-small";
    continueButton.textContent = "继续编辑";
    continueButton.addEventListener("click", function () { setPendingFromUrl(output.url); });
    actions.appendChild(continueButton);
    (task.outputs || []).forEach(function (item) {
      if (item === output) return;
      if (item.kind === "image" && !options.extraImages) return;
      if (item.kind !== "image" && item.kind !== "svg" && item.kind !== "json" && item.kind !== "html") return;
      var extra = document.createElement("a");
      extra.className = "btn-secondary btn-small";
      extra.href = item.url;
      extra.download = item.name || "artifact";
      extra.textContent = item.name || "产物";
      actions.appendChild(extra);
    });
    msg.root.appendChild(actions);
    var status = document.createElement("div");
    status.className = "msg-status";
    status.textContent = options.label || "完成";
    msg.root.appendChild(status);
    persistMessage("assistant", options.label || "完成", [], task.outputs || []);
    requestAnimationFrame(scrollChat);
    setTimeout(scrollChat, 120);
  }

  async function runTask(taskId, onUpdate) {
    showWorkflowLink(taskId);
    for (var i = 0; i < 600; i += 1) {
      var task = await api("/api/v1/tasks/" + taskId);
      if (onUpdate) onUpdate(task);
      if (task.status === "done" || task.status === "failed" || task.status === "cancelled") return task;
      await sleep(700);
    }
    throw new Error("任务超时");
  }

  function showWorkflowLink(taskId) {
    var link = $("#workflow-link");
    if (!link || !taskId) return;
    link.href = "/workflow.html?task=" + taskId;
    link.classList.remove("hidden");
  }

  function openImageFull(src) {
    if (!src) return;
    var overlay = document.createElement("div");
    overlay.style.cssText = "position:fixed;inset:0;background:rgba(0,0,0,.82);z-index:400;display:flex;align-items:center;justify-content:center;cursor:zoom-out;padding:24px;";
    var img = document.createElement("img");
    img.src = src;
    img.style.cssText = "max-width:100%;max-height:100%;border-radius:12px;box-shadow:0 12px 48px rgba(0,0,0,.5);";
    overlay.appendChild(img);
    overlay.addEventListener("click", function () { overlay.remove(); });
    document.body.appendChild(overlay);
  }

  function taskError(task) {
    return (task.error && task.error.message) || "任务失败";
  }

  async function addResultFromTask(msg, task, options) {
    if (task.status !== "done") throw new Error(taskError(task));
    renderResult(msg, task, options);
  }

  function makeFullMask(width, height) {
    var canvas = document.createElement("canvas");
    canvas.width = width;
    canvas.height = height;
    var ctx = canvas.getContext("2d");
    ctx.fillStyle = "#fff";
    ctx.fillRect(0, 0, width, height);
    return canvas.toDataURL("image/png").split(",")[1];
  }

  async function sendMessage() {
    var prompt = $("#prompt").value.trim();
    var images = (state.pendings || []).slice();
    var pending = images[0] || null;
    if (!prompt && images.length === 0) { toast("输入提示词或先上传图片", true); return; }
    if (!prompt && images.length > 0) { toast("请描述要对这张图做什么", true); return; }
    addUser(prompt, pending ? pending.dataUrl : null);
    if (images.length > 1) {
      // 多图时把其余输入也塞进同一条消息的缩略图里
      var extra = $(".msg-user:last-child .msg-bubble");
      if (extra) images.slice(1).forEach(function (item) {
        var img = document.createElement("img");
        img.className = "msg-image msg-image-thumb";
        img.src = item.dataUrl;
        img.title = item.name || "输入图";
        extra.appendChild(img);
      });
    }
    $("#prompt").value = "";
    resizePrompt();
    var pendingsSnapshot = images;
    clearPending();
    var msg = addAssistant("提交中…");
    var textModel = (function () {
      var provider = state.config && state.config.providers && state.config.providers[0];
      return !!(provider && provider.text_model);
    })();
    try {
      // —— 自然语言任务链：配置了文本模型时先拆解 ——
      if (textModel && prompt) {
        var planData;
        try {
          planData = await api("/api/v1/plan", {
            method: "POST",
            body: JSON.stringify({ instruction: prompt, image_count: pendingsSnapshot.length })
          });
        } catch (planError) {
          if (planError.code !== "text_model_not_configured") {
            planData = null; // 静默回退单任务
          }
        }
        if (planData && Array.isArray(planData.plan) && planData.plan.length >= 2) {
          var chainData = await api("/api/v1/chain", {
            method: "POST",
            body: JSON.stringify({
              plan: planData.plan,
              images: pendingsSnapshot.map(function (item) { return item.base64; })
            })
          });
          showWorkflowLink(chainData.task_id);
          setStatusText(msg, "任务链 " + planData.plan.length + " 步执行中…（点下方链接看实时图谱）");
          var chainTask = await runTask(chainData.task_id, function (t) {
            setStatusText(msg, (t.stage || "任务链") + " · " + Math.round((t.progress || 0) * 100) + "%");
          });
          await addResultFromTask(msg, chainTask, {
            label: "任务链完成（" + planData.plan.length + " 步 · 已加入法线画廊）",
            preferred: "final.png"
          });
          toast("已按计划执行 " + planData.plan.length + " 步；画廊页可看到新增样本");
          return;
        }
        if (msg.bubble.textContent === "提交中…") setStatusText(msg, "单任务执行中…");
      }
      if (pending) {
        var mask = makeFullMask(pending.width, pending.height);
        var data = await api("/api/v1/edit", {
          method: "POST",
          body: JSON.stringify({
            image_base64: pending.base64,
            mask_base64: mask,
            prompt: prompt,
            options: { feather_px: 0, erode_px: 0 }
          })
        });
        showWorkflowLink(data.task_id);
        var task = await runTask(data.task_id, function (t) {
          setStatusText(msg, (t.stage || "编辑中") + " · " + Math.round((t.progress || 0) * 100) + "%");
        });
        await addResultFromTask(msg, task, { label: "精准编辑完成" });
      } else {
        var generated = await api("/api/v1/generate", { method: "POST", body: JSON.stringify({ prompt: prompt, size: "1024x1024" }) });
        showWorkflowLink(generated.task_id);
        var genTask = await runTask(generated.task_id, function (t) {
          setStatusText(msg, (t.stage || "生成中") + " · " + Math.round((t.progress || 0) * 100) + "%");
        });
        await addResultFromTask(msg, genTask, { label: "生成完成" });
      }
    } catch (error) {
      msg.bubble.textContent = "失败：" + error.message;
    }
  }

  /* ---------- transparent tool ---------- */
  async function runTransparent() {
    if (!state.pending) { toast("先上传一张图片，再点抠图", true); return; }
    var pending = state.pending;
    addUser("抠掉背景，输出透明 PNG", pending.dataUrl);
    clearPending();
    var msg = addAssistant("上传/排队…");
    try {
      var blob = await (await fetch(pending.dataUrl)).blob();
      var form = new FormData();
      form.append("file", blob, pending.name || "input.png");
      form.append("mode", "cutout");
      var data = await api("/api/v1/transparent", { method: "POST", body: form });
      var task = await runTask(data.task_id, function (t) {
        setStatusText(msg, (t.stage || "抠图中") + " · " + Math.round((t.progress || 0) * 100) + "%");
      });
      await addResultFromTask(msg, task, { label: "抠图完成", checker: true, alt: "透明抠图" });
    } catch (error) {
      msg.bubble.textContent = "抠图失败：" + error.message;
    }
  }

  /* ---------- mask / pick drawer ---------- */
  function openLauncher() {
    var modal = $("#launcher-modal");
    if (!modal) return;
    var health = state.health || {};
    var ready = health.provider_ready ? "Provider 就绪" : "Provider 未配置";
    var models = health.models_ready ? "本地模型就绪" : "本地模型未就绪";
    $("#launcher-status").textContent =
      "v" + (health.version || "0.1.4") + " · " + ready + " · " + models + " · http://127.0.0.1:8266";
    modal.classList.remove("hidden");
    document.body.classList.add("viewer-open");
  }

  function closeLauncher() {
    var modal = $("#launcher-modal");
    if (!modal) return;
    modal.classList.add("hidden");
    document.body.classList.remove("viewer-open");
  }

  function openNormalViewer(viewer) {
    var modal = $("#normal-viewer");
    var frame = $("#normal-viewer-frame");
    if (!modal || !frame) return;
    var params = new URLSearchParams({
      color: viewer.color,
      normal: viewer.normal,
      depth: viewer.depth,
      title: viewer.title || "感知结果 · 2.5D"
    });
    frame.src = "/gallery/viewer.html?" + params.toString();
    modal.classList.remove("hidden");
    document.body.classList.add("viewer-open");
  }

  function closeNormalViewer() {
    var modal = $("#normal-viewer");
    var frame = $("#normal-viewer-frame");
    if (!modal || !frame) return;
    modal.classList.add("hidden");
    frame.src = "about:blank";
    document.body.classList.remove("viewer-open");
  }

  function openDrawer(title, mode) {
    drawer.mode = mode;
    $("#drawer-title").textContent = title;
    $("#tool-drawer").classList.remove("hidden");
    $("#drawer-body").innerHTML = [
      '<div class="mask-stage"><img id="drawer-base" alt="底图"><canvas id="drawer-mask"></canvas></div>',
      '<div class="drawer-tools">',
      '<button id="drawer-brush" class="btn-secondary btn-small active" type="button">画笔</button>',
      '<button id="drawer-eraser" class="btn-secondary btn-small" type="button">橡皮</button>',
      '<button id="drawer-pick" class="btn-secondary btn-small" type="button">点选对象</button>',
      '<label class="brush-label">笔刷 <input id="drawer-brush-size" type="range" min="4" max="120" value="40"></label>',
      '<button id="drawer-clear" class="btn-secondary btn-small" type="button">清空</button>',
      '</div>',
      '<div class="drawer-row"><textarea id="drawer-prompt" placeholder="描述蒙版内要怎么改…"></textarea>',
      '<button id="drawer-apply" class="btn-primary">应用编辑</button></div>',
      '<p id="drawer-status" class="hint">涂抹要改的区域；点“点选对象”后单击图片可自动分割。</p>'
    ].join("");
    var image = $("#drawer-base");
    image.onload = function () {
      var canvas = $("#drawer-mask");
      canvas.width = image.naturalWidth;
      canvas.height = image.naturalHeight;
      drawer.display = canvas;
      drawer.ctx = canvas.getContext("2d");
      drawer.off = document.createElement("canvas");
      drawer.off.width = canvas.width;
      drawer.off.height = canvas.height;
      drawer.offCtx = drawer.off.getContext("2d");
      drawer.has = false;
      drawer.tool = mode === "pick" ? "pick" : "brush";
      clearDrawerMask();
      fitDrawerCanvas();
      requestAnimationFrame(fitDrawerCanvas);
      bindDrawerCanvas();
      $("#drawer-pick").classList.toggle("active", drawer.tool === "pick");
      $("#drawer-brush").classList.toggle("active", drawer.tool === "brush");
    };
    image.src = state.pending ? state.pending.dataUrl : "";
    if (!state.pending) {
      $("#drawer-status").textContent = "请先在输入框旁点「+」上传图片。";
    }
    bindDrawerControls();
  }

  function closeDrawer() {
    $("#tool-drawer").classList.add("hidden");
    drawer.mode = null;
  }

  function fitDrawerCanvas() {
    var base = $("#drawer-base");
    var canvas = $("#drawer-mask");
    if (!base || !canvas || !base.clientWidth) return;
    canvas.style.width = base.clientWidth + "px";
    canvas.style.height = base.clientHeight + "px";
  }

  function paintDrawer(ctx, x, y, erase, white) {
    ctx.save();
    ctx.globalCompositeOperation = erase ? "destination-out" : "source-over";
    ctx.fillStyle = erase ? "#000" : (white ? "#fff" : "rgba(239,68,68,0.58)");
    ctx.beginPath();
    ctx.arc(x, y, drawer.brush, 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();
  }

  function drawerPoint(event) {
    var rect = drawer.display.getBoundingClientRect();
    return {
      x: ((event.clientX - rect.left) / rect.width) * drawer.display.width,
      y: ((event.clientY - rect.top) / rect.height) * drawer.display.height
    };
  }

  function bindDrawerCanvas() {
    var canvas = drawer.display;
    if (!canvas) return;
    canvas.addEventListener("pointerdown", function (event) {
      if (drawer.tool === "pick") { pickObject(drawerPoint(event)); return; }
      canvas.setPointerCapture(event.pointerId);
      drawer.drawing = true;
      drawer.last = drawerPoint(event);
      paintDrawer(drawer.ctx, drawer.last.x, drawer.last.y, drawer.tool === "eraser", false);
      paintDrawer(drawer.offCtx, drawer.last.x, drawer.last.y, drawer.tool === "eraser", true);
      drawer.has = true;
    });
    canvas.addEventListener("pointermove", function (event) {
      if (!drawer.drawing) return;
      var point = drawerPoint(event);
      var last = drawer.last || point;
      var dx = point.x - last.x;
      var dy = point.y - last.y;
      var steps = Math.max(1, Math.floor(Math.hypot(dx, dy) / Math.max(2, drawer.brush / 2)));
      for (var i = 1; i <= steps; i += 1) {
        var x = last.x + (dx * i) / steps;
        var y = last.y + (dy * i) / steps;
        paintDrawer(drawer.ctx, x, y, drawer.tool === "eraser", false);
        paintDrawer(drawer.offCtx, x, y, drawer.tool === "eraser", true);
      }
      drawer.last = point;
      drawer.has = true;
    });
    var stop = function () { drawer.drawing = false; drawer.last = null; };
    canvas.addEventListener("pointerup", stop);
    canvas.addEventListener("pointercancel", stop);
  }

  function bindDrawerControls() {
    var setTool = function (tool) {
      drawer.tool = tool;
      ["brush", "eraser", "pick"].forEach(function (name) {
        var button = $("#drawer-" + name);
        if (button) button.classList.toggle("active", name === tool);
      });
    };
    if ($("#drawer-brush")) $("#drawer-brush").addEventListener("click", function () { setTool("brush"); });
    if ($("#drawer-eraser")) $("#drawer-eraser").addEventListener("click", function () { setTool("eraser"); });
    if ($("#drawer-pick")) $("#drawer-pick").addEventListener("click", function () { setTool("pick"); });
    if ($("#drawer-clear")) $("#drawer-clear").addEventListener("click", clearDrawerMask);
    if ($("#drawer-brush-size")) $("#drawer-brush-size").addEventListener("input", function () { drawer.brush = Number(this.value || 40); });
    if ($("#drawer-apply")) $("#drawer-apply").addEventListener("click", applyDrawerEdit);
    $("#drawer-close").addEventListener("click", closeDrawer);
    window.addEventListener("resize", fitDrawerCanvas);
  }

  function clearDrawerMask() {
    if (drawer.display) drawer.ctx.clearRect(0, 0, drawer.display.width, drawer.display.height);
    if (drawer.off) drawer.offCtx.clearRect(0, 0, drawer.off.width, drawer.off.height);
    drawer.has = false;
  }

  function exportDrawerMask() {
    if (!drawer.off || !drawer.has) return null;
    var source = drawer.offCtx.getImageData(0, 0, drawer.off.width, drawer.off.height);
    var out = document.createElement("canvas");
    out.width = drawer.off.width;
    out.height = drawer.off.height;
    var ctx = out.getContext("2d");
    var image = ctx.createImageData(out.width, out.height);
    for (var i = 0; i < source.data.length; i += 4) {
      var on = source.data[i + 3] > 0;
      image.data[i] = on ? 255 : 0;
      image.data[i + 1] = on ? 255 : 0;
      image.data[i + 2] = on ? 255 : 0;
      image.data[i + 3] = 255;
    }
    ctx.putImageData(image, 0, 0);
    return out.toDataURL("image/png").split(",")[1];
  }

  function applyDrawerMaskImage(maskImage) {
    if (!drawer.off) return;
    var width = drawer.off.width;
    var height = drawer.off.height;
    var tmp = document.createElement("canvas");
    tmp.width = width;
    tmp.height = height;
    var tctx = tmp.getContext("2d");
    tctx.drawImage(maskImage, 0, 0, width, height);
    var data = tctx.getImageData(0, 0, width, height);
    for (var i = 0; i < data.data.length; i += 4) {
      var on = data.data[i];
      data.data[i] = 255;
      data.data[i + 1] = 255;
      data.data[i + 2] = 255;
      data.data[i + 3] = on;
    }
    tctx.putImageData(data, 0, 0);
    drawer.offCtx.clearRect(0, 0, width, height);
    drawer.offCtx.drawImage(tmp, 0, 0);
    drawer.ctx.clearRect(0, 0, width, height);
    drawer.ctx.save();
    drawer.ctx.drawImage(tmp, 0, 0);
    drawer.ctx.globalCompositeOperation = "source-in";
    drawer.ctx.fillStyle = "rgba(239,68,68,0.9)";
    drawer.ctx.fillRect(0, 0, width, height);
    drawer.ctx.restore();
    drawer.has = true;
  }

  async function pickObject(point) {
    if (!state.pending) { toast("先上传图片", true); return; }
    $("#drawer-status").textContent = "SAM 点选分割中…";
    try {
      var data = await api("/api/v1/segment", {
        method: "POST",
        body: JSON.stringify({ image_base64: state.pending.base64, points: [[point.x, point.y]] })
      });
      var task = await runTask(data.task_id, function (t) {
        $("#drawer-status").textContent = (t.stage || "分割中") + " · " + Math.round((t.progress || 0) * 100) + "%";
      });
      if (task.status !== "done") throw new Error(taskError(task));
      var output = (task.outputs || []).filter(function (item) { return item.name === "mask.png"; })[0];
      if (!output) throw new Error("没有 mask 输出");
      var response = await fetch(output.url + "?t=" + Date.now(), { credentials: "same-origin" });
      var blob = await response.blob();
      var objectUrl = URL.createObjectURL(blob);
      var image = new Image();
      image.onload = function () {
        applyDrawerMaskImage(image);
        URL.revokeObjectURL(objectUrl);
        $("#drawer-status").textContent = "已选中对象；可继续涂抹或应用编辑。";
      };
      image.src = objectUrl;
    } catch (error) {
      $("#drawer-status").textContent = "分割失败：" + error.message;
      toast("分割失败：" + error.message, true);
    }
  }

  async function applyDrawerEdit() {
    if (!state.pending) { toast("先上传图片", true); return; }
    var prompt = $("#drawer-prompt").value.trim();
    var mask = exportDrawerMask();
    if (!mask) { toast("请先涂抹或点选要改的区域", true); return; }
    if (!prompt) { toast("请填写编辑提示词", true); return; }
    var pending = state.pending;
    closeDrawer();
    addUser(prompt, pending.dataUrl);
    clearPending();
    var msg = addAssistant("提交编辑…");
    try {
      var data = await api("/api/v1/edit", {
        method: "POST",
        body: JSON.stringify({
          image_base64: pending.base64,
          mask_base64: mask,
          prompt: prompt,
          options: {
            feather_px: Number(($("#drawer-feather") || {}).value || 2),
            erode_px: Number(($("#drawer-erode") || {}).value || 2)
          }
        })
      });
      var task = await runTask(data.task_id, function (t) {
        setStatusText(msg, (t.stage || "编辑中") + " · " + Math.round((t.progress || 0) * 100) + "%");
      });
      await addResultFromTask(msg, task, { label: "精准编辑完成" });
    } catch (error) {
      msg.bubble.textContent = "编辑失败：" + error.message;
    }
  }

  /* ---------- tool routing ---------- */
  function promptTargets() {
    return ($("#prompt").value || "")
      .split(/[,，、]/)
      .map(function (item) { return item.trim(); })
      .filter(Boolean)
      .slice(0, 8);
  }

  async function runLayers(mode) {
    if (!state.pending) { toast("先上传一张图片，再拆图层", true); return; }
    var anime = mode === "anime";
    var pending = state.pending;
    var objects = anime ? [] : promptTargets();
    addUser(anime ? "See-through 动漫分层" : (objects.length ? "拆图层：" + objects.join("、") : "拆图层"), pending.dataUrl);
    clearPending();
    var msg = addAssistant(anime ? "See-through 动漫分层推理中（首次会下载权重，约 5–10 分钟）…" : "图层拆解中…");
    try {
      var data = await api("/api/v1/layers", {
        method: "POST",
        body: JSON.stringify({ image_base64: pending.base64, mode: anime ? "anime" : "photo", objects: objects, text_layers: true, resolution: anime ? 512 : 768, steps: anime ? 8 : 20 })
      });
      var task = await runTask(data.task_id, function (t) {
        setStatusText(msg, (t.stage || "拆层中") + " · " + Math.round((t.progress || 0) * 100) + "%");
      });
      if (task.status !== "done") throw new Error(taskError(task));
      renderResult(msg, task, { preferred: "composite.png", label: anime ? "See-through 动漫分层完成" : "图层拆解完成", checker: anime });
      var labels = (task.outputs || []).filter(function (item) { return item.layer_kind; }).map(function (item) { return item.label; }).filter(Boolean);
      if (labels.length) addSystem("图层：" + labels.join("、"));
      if (anime) addSystem("See-through 8GB/512 为实验性输出；官方 1280 干净分层建议 12GB+ 显存。");
    } catch (error) {
      msg.bubble.textContent = (anime ? "动漫分层失败：" : "图层拆解失败：") + error.message;
    }
  }

  async function runSvg() {
    if (!state.pending) { toast("先上传一张图片，再转 SVG", true); return; }
    var pending = state.pending;
    var objects = promptTargets();
    addUser(objects.length ? "转分层 SVG：" + objects.join("、") : "转分层 SVG", pending.dataUrl);
    clearPending();
    var msg = addAssistant("分层 SVG 生成中（百度 Unlimited-SVG Q4 逐对象矢量化，CPU 约 1–3 分钟/对象）…");
    try {
      var data = await api("/api/v1/svg", {
        method: "POST",
        body: JSON.stringify({ mode: "i2svg", image_base64: pending.base64, objects: objects, text_layers: true, use_unlimited_svg: true })
      });
      var task = await runTask(data.task_id, function (t) {
        setStatusText(msg, (t.stage || "生成 SVG 中") + " · " + Math.round((t.progress || 0) * 100) + "%");
      });
      if (task.status !== "done") throw new Error(taskError(task));
      renderResult(msg, task, { preferred: "preview.png", label: "分层 SVG 完成" });
    } catch (error) {
      msg.bubble.textContent = "SVG 生成失败：" + error.message;
    }
  }

  async function runPerceive() {
    if (!state.pending) { toast("先上传一张图片，再做感知", true); return; }
    var pending = state.pending;
    var targets = promptTargets();
    addUser(targets.length ? "感知：" + targets.join("、") : "感知：深度 / 实例 / 法线", pending.dataUrl);
    clearPending();
    var msg = addAssistant("深度/实例/法线计算中…");
    try {
      var data = await api("/api/v1/perceive", {
        method: "POST",
        body: JSON.stringify({ image_base64: pending.base64, tasks: ["depth", "normals", "instances"], targets: targets })
      });
      var task = await runTask(data.task_id, function (t) {
        setStatusText(msg, (t.stage || "感知中") + " · " + Math.round((t.progress || 0) * 100) + "%");
      });
      if (task.status !== "done") throw new Error(taskError(task));
      var byName = {};
      (task.outputs || []).forEach(function (item) { byName[item.name] = item.url; });
      var viewer = null;
      if (byName["source.png"] && byName["normals.png"] && byName["depth_gray.png"]) {
        viewer = {
          color: byName["source.png"],
          normal: byName["normals.png"],
          depth: byName["depth_gray.png"],
          title: "感知结果 · 2.5D"
        };
      }
      renderResult(msg, task, {
        preferred: "depth_color.png",
        label: "深度 / 法线 / 实例完成",
        previewNames: ["depth_color.png", "normals.png", "depth_gray.png", "instances.png"],
        viewer: viewer,
        extraImages: true
      });
    } catch (error) {
      msg.bubble.textContent = "感知失败：" + error.message;
    }
  }

  function openTryonDrawer() {
    if (!state.pending) { toast("先上传人像，再试穿", true); return; }
    $("#drawer-title").textContent = "虚拟试穿";
    $("#tool-drawer").classList.remove("hidden");
    $("#drawer-body").innerHTML = [
      '<div class="drawer-row" style="align-items:center;gap:12px">',
      '<img id="tryon-person-preview" style="width:72px;height:72px;object-fit:cover;border-radius:8px" alt="人像">',
      '<label class="file-btn btn-secondary btn-small">选择服装图<input id="tryon-garment" type="file" accept="image/png,image/jpeg,image/webp" hidden></label>',
      '<span id="tryon-file-name" class="hint">未选择服装图</span>',
      '</div>',
      '<div class="drawer-row"><textarea id="tryon-prompt" placeholder="保持人物姿态与背景，让图 1 的人穿上图 2 的服装"></textarea>',
      '<button id="tryon-apply" class="btn-primary">生成试穿</button></div>',
      '<p id="tryon-status" class="hint">人像已就绪；选择服装图后生成。</p>'
    ].join("");
    $("#tryon-person-preview").src = state.pending.dataUrl;
    $("#drawer-close").onclick = closeDrawer;
    var garmentData = null;
    $("#tryon-garment").addEventListener("change", function () {
      var file = this.files && this.files[0];
      if (!file) return;
      $("#tryon-file-name").textContent = file.name;
      var reader = new FileReader();
      reader.onload = function () { garmentData = reader.result; };
      reader.readAsDataURL(file);
    });
    $("#tryon-apply").addEventListener("click", async function () {
      if (!garmentData) { toast("请选择服装图", true); return; }
      var person = state.pending;
      var prompt = $("#tryon-prompt").value.trim() || "Put the garment from image 2 on the person in image 1. Keep pose, body and background.";
      closeDrawer();
      addUser(prompt, person.dataUrl);
      clearPending();
      var msg = addAssistant("试穿生成中…");
      try {
        var data = await api("/api/v1/tryon", {
          method: "POST",
          body: JSON.stringify({ person_base64: person.base64, garment_base64: garmentData.split(",")[1], mode: "api", prompt: prompt })
        });
        var task = await runTask(data.task_id, function (t) {
          setStatusText(msg, (t.stage || "试穿中") + " · " + Math.round((t.progress || 0) * 100) + "%");
        });
        if (task.status !== "done") throw new Error(taskError(task));
        renderResult(msg, task, { preferred: "tryon.png", label: "试穿完成" });
      } catch (error) {
        msg.bubble.textContent = "试穿失败：" + error.message;
      }
    });
  }

  /* ---------- PDF drawer ---------- */
  function pdfImageUrl(index) {
    return "/api/v1/pdf/current/pages/" + index + "/image?t=" + Date.now();
  }

  function setDrawerHint(id, text) {
    var el = $("#" + id);
    if (el) el.textContent = text;
  }

  function renderPdfPages(pages) {
    var grid = $("#pdf-pages");
    if (!grid) return;
    grid.innerHTML = "";
    if (!pages.length) {
      var empty = document.createElement("p");
      empty.className = "hint pdf-empty";
      empty.textContent = "还没有 PDF。选择文件并上传后，这里会显示页面缩略图。";
      grid.appendChild(empty);
      return;
    }
    pages.forEach(function (page, index) {
      var card = document.createElement("div");
      card.className = "pdf-page";
      var image = document.createElement("img");
      image.src = pdfImageUrl(page.index);
      image.alt = "第 " + (page.index + 1) + " 页";
      image.loading = "lazy";
      card.appendChild(image);
      var meta = document.createElement("div");
      meta.className = "pdf-page-meta";
      meta.textContent = "第 " + (page.index + 1) + " 页 · " + page.width + "×" + page.height;
      card.appendChild(meta);
      var actions = document.createElement("div");
      actions.className = "pdf-page-actions";
      var use = document.createElement("button");
      use.className = "btn-secondary btn-small";
      use.type = "button";
      use.textContent = "设为底图";
      use.addEventListener("click", function () {
        setPendingFromUrl("/api/v1/pdf/current/pages/" + page.index + "/image?t=" + Date.now());
        closeDrawer();
      });
      var rotate = document.createElement("button");
      rotate.className = "btn-secondary btn-small";
      rotate.type = "button";
      rotate.textContent = "↻ 旋转 90°";
      rotate.addEventListener("click", function () { rotatePdfPage(page.index); });
      actions.appendChild(use);
      actions.appendChild(rotate);
      card.appendChild(actions);
      if (page.text) {
        var details = document.createElement("details");
        details.className = "pdf-page-text";
        var summary = document.createElement("summary");
        summary.textContent = "页面文本";
        var body = document.createElement("p");
        body.textContent = String(page.text).slice(0, 600);
        details.appendChild(summary);
        details.appendChild(body);
        card.appendChild(details);
      }
      grid.appendChild(card);
    });
  }

  async function loadPdfPages() {
    try {
      var meta = await api("/api/v1/pdf/current/pages");
      renderPdfPages(meta.pages || []);
      setDrawerHint("pdf-status", "共 " + (meta.page_count || 0) + " 页。选一页设为底图后即可继续输入编辑指令。");
    } catch (error) {
      renderPdfPages([]);
      setDrawerHint("pdf-status", "尚未上传 PDF。选择文件后上传，最多 20 页 / 50MB。");
    }
  }

  async function uploadPdfFile(file) {
    if (!file) return;
    if (!/\.pdf$/i.test(file.name) && file.type !== "application/pdf") {
      toast("请选择 PDF 文件", true);
      return;
    }
    setDrawerHint("pdf-status", "上传并解析中…");
    var form = new FormData();
    form.append("file", file, file.name);
    try {
      var data = await api("/api/v1/pdf", { method: "POST", body: form });
      renderPdfPages(data.pages || []);
      setDrawerHint("pdf-status", "已载入 " + (data.pages || []).length + " 页。选一页设为底图后继续编辑。");
    } catch (error) {
      setDrawerHint("pdf-status", "上传失败：" + error.message);
      toast("PDF 上传失败：" + error.message, true);
    }
  }

  async function rotatePdfPage(index) {
    try {
      var rotate = {};
      rotate[index] = 90;
      var meta = await api("/api/v1/pdf/current/pages", {
        method: "POST",
        body: JSON.stringify({ rotate: rotate })
      });
      renderPdfPages(meta.pages || []);
      setDrawerHint("pdf-status", "已旋转第 " + (index + 1) + " 页 90°。");
    } catch (error) {
      toast("旋转失败：" + error.message, true);
    }
  }

  function openPdfDrawer() {
    drawer.mode = "pdf";
    $("#drawer-title").textContent = "PDF 页面";
    $("#tool-drawer").classList.remove("hidden");
    $("#drawer-body").innerHTML = [
      '<div class="drawer-section pdf-upload">',
      '<input id="pdf-file" type="file" accept="application/pdf,.pdf" hidden>',
      '<button id="pdf-pick" class="btn-secondary btn-small" type="button">选择 PDF…</button>',
      '<span id="pdf-status" class="hint">选择 PDF 后上传；解析完成后可旋转或设为底图。</span>',
      '</div>',
      '<div id="pdf-pages" class="pdf-grid"><p class="hint">正在读取…</p></div>'
    ].join("");
    $("#pdf-pick").addEventListener("click", function () { $("#pdf-file").click(); });
    $("#pdf-file").addEventListener("change", function () {
      var file = this.files && this.files[0];
      if (file) uploadPdfFile(file);
      this.value = "";
    });
    loadPdfPages();
  }

  /* ---------- storyboard drawer ---------- */
  function setStoryboardStatus(text) { setDrawerHint("sb-status", text); }

  function renderStoryboardResult(task) {
    var grid = $("#sb-results");
    var links = $("#sb-links");
    if (!grid) return;
    grid.innerHTML = "";
    links.innerHTML = "";
    var images = (task.outputs || []).filter(function (item) {
      return item.kind === "image" && /^scene_\d+\.png$/.test(item.name || "");
    });
    images.sort(function (a, b) {
      return parseInt(a.name.match(/\d+/)[0], 10) - parseInt(b.name.match(/\d+/)[0], 10);
    });
    images.forEach(function (item, index) {
      var card = document.createElement("figure");
      card.className = "storyboard-card";
      var image = document.createElement("img");
      image.src = item.url + "?t=" + Date.now();
      image.alt = "场景 " + (index + 1);
      image.loading = "lazy";
      var caption = document.createElement("figcaption");
      caption.textContent = "场景 " + (index + 1);
      var use = document.createElement("button");
      use.className = "btn-secondary btn-small";
      use.type = "button";
      use.textContent = "继续编辑";
      use.addEventListener("click", function () { setPendingFromUrl(item.url); closeDrawer(); });
      card.appendChild(image);
      card.appendChild(caption);
      card.appendChild(use);
      grid.appendChild(card);
    });
    (task.outputs || []).forEach(function (item) {
      if (item.kind !== "html" && item.kind !== "json") return;
      var link = document.createElement("a");
      link.className = "btn-secondary btn-small";
      link.href = item.url;
      link.textContent = item.kind === "html" ? "打开 HTML 故事板" : "下载 storyboard.json";
      if (item.kind === "html") {
        link.target = "_blank";
        link.rel = "noopener";
      } else {
        link.download = item.name || "storyboard.json";
      }
      links.appendChild(link);
    });
  }

  async function runStoryboard() {
    var brief = ($("#sb-brief").value || "").trim();
    if (!brief) { toast("先写一句故事板 brief", true); return; }
    var count = Number($("#sb-count").value || 6);
    var button = $("#sb-run");
    if (button && button.disabled) return;
    if (button) button.disabled = true;
    addUser("生成故事板：" + brief);
    var msg = addAssistant("提交故事板…");
    try {
      var data = await api("/api/v1/storyboard", {
        method: "POST",
        body: JSON.stringify({ brief: brief, scene_count: count })
      });
      var task = await runTask(data.task_id, function (t) {
        var text = (t.stage || "生成中") + " · " + Math.round((t.progress || 0) * 100) + "%";
        setStatusText(msg, text);
        setStoryboardStatus(text);
      });
      if (task.status !== "done") throw new Error(taskError(task));
      renderStoryboardResult(task);
      renderResult(msg, task, { preferred: "scene_0.png", label: "故事板完成", extraImages: true });
      setStoryboardStatus("完成：已生成 " + (task.outputs || []).filter(function (item) { return item.kind === "image"; }).length + " 个场景。");
    } catch (error) {
      msg.bubble.textContent = "故事板失败：" + error.message;
      setStoryboardStatus("失败：" + error.message);
    } finally {
      if (button) button.disabled = false;
    }
  }

  function openStoryboardDrawer() {
    drawer.mode = "storyboard";
    $("#drawer-title").textContent = "故事板";
    $("#tool-drawer").classList.remove("hidden");
    $("#drawer-body").innerHTML = [
      '<div class="drawer-section">',
      '<textarea id="sb-brief" class="drawer-textarea" placeholder="描述故事：角色、场景、风格、镜头节奏…例如：一只橘猫在雨夜便利店门口等主人，电影感，固定角色与配色"></textarea>',
      '<div class="drawer-tools">',
      '<label class="brush-label">场景数 <select id="sb-count">',
      '<option value="4">4</option><option value="6" selected>6</option><option value="8">8</option><option value="10">10</option><option value="12">12</option>',
      '</select></label>',
      '<button id="sb-run" class="btn-primary" type="button">生成故事板</button>',
      '</div>',
      '<p id="sb-status" class="hint">配置了「文本模型」时会先由它设计分镜，再逐场景生图；未配置则按 brief 模板拆分。遵循 20 并发与每 20 次休息 60 秒的闸门。</p>',
      '</div>',
      '<div id="sb-results" class="storyboard-grid"></div>',
      '<div id="sb-links" class="drawer-actions"></div>'
    ].join("");
    $("#sb-run").addEventListener("click", runStoryboard);
    $("#sb-brief").focus();
  }

  function handleTool(tool) {
    $$(".tool-chip").forEach(function (button) { button.classList.toggle("active", button.dataset.tool === tool); });
    if (tool === "pdf") { openPdfDrawer(); return; }
    if (tool === "storyboard") { openStoryboardDrawer(); return; }
    if (tool === "transparent") { runTransparent(); return; }
    if (tool === "mask" || tool === "pick") {
      if (!state.pending) { toast("先上传一张图片，再使用精准编辑", true); return; }
      openDrawer(tool === "pick" ? "点选对象" : "精准编辑", tool);
      return;
    }
    if (tool === "layers") { runLayers(); return; }
    if (tool === "anime") { runLayers("anime"); return; }
    if (tool === "svg") { runSvg(); return; }
    if (tool === "perceive") { runPerceive(); return; }
    if (tool === "tryon") { openTryonDrawer(); return; }
  }

  function resizePrompt() {
    var prompt = $("#prompt");
    if (!prompt) return;
    prompt.style.height = "auto";
    prompt.style.height = Math.min(180, prompt.scrollHeight) + "px";
  }

  function applyTheme(theme) {
    document.documentElement.setAttribute("data-theme", theme);
    try { localStorage.setItem("nb_theme", theme); } catch (e) { /* ignore */ }
    var moon = $("#theme-icon-moon");
    var sun = $("#theme-icon-sun");
    if (moon && sun) {
      moon.classList.toggle("hidden", theme === "dark");
      sun.classList.toggle("hidden", theme !== "dark");
    }
  }

  function bind() {
    $("#attach-btn").addEventListener("click", function () { $("#attach-input").click(); });
    $("#attach-input").addEventListener("change", function () {
      var files = Array.prototype.slice.call(this.files || []);
      files.slice(0, 3).forEach(function (file) { setPendingFromFile(file); });
      if (files.length > 3) toast("最多 3 张输入图", true);
      this.value = "";
    });
    $("#send-btn").addEventListener("click", sendMessage);
    $("#prompt").addEventListener("input", resizePrompt);
    $("#prompt").addEventListener("keydown", function (event) {
      if (event.key === "Enter" && !event.shiftKey) { event.preventDefault(); sendMessage(); }
    });
    $$(".tool-chip").forEach(function (button) {
      button.addEventListener("click", function () { handleTool(button.dataset.tool); });
    });
    $$(".suggestion").forEach(function (button) {
      button.addEventListener("click", function () {
        $("#prompt").value = button.dataset.suggestion || "";
        resizePrompt();
        $("#prompt").focus();
      });
    });
    $("#new-chat").addEventListener("click", newChat);
    $("#theme-toggle").addEventListener("click", function () {
      var current = document.documentElement.getAttribute("data-theme");
      applyTheme(current === "dark" ? "light" : "dark");
    });
    $("#btn-settings").addEventListener("click", openSettings);
    $("#btn-history").addEventListener("click", openHistory);
    $("#btn-launcher").addEventListener("click", openLauncher);
    $("#history-close").addEventListener("click", closeHistory);
    $("#history-new").addEventListener("click", newChat);
    $("#history-undo").addEventListener("click", undoLastTurn);
    $("#launcher-close").addEventListener("click", closeLauncher);
    $$("#launcher-modal [data-action]").forEach(function (button) {
      button.addEventListener("click", function () {
        var action = button.dataset.action;
        closeLauncher();
        if (action === "new-chat") newChat();
        if (action === "history") openHistory();
        if (action === "settings") openSettings();
        if (action === "pdf") openPdfDrawer();
        if (action === "storyboard") openStoryboardDrawer();
      });
    });
    var copyStart = $("#copy-start-cmd");
    if (copyStart) copyStart.addEventListener("click", function () {
      var text = "start.cmd";
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(text).then(function () { toast("已复制启动命令"); });
      } else {
        toast("请直接下载 start.cmd", true);
      }
    });
    $("#launcher-modal").addEventListener("click", function (event) {
      if (event.target === $("#launcher-modal")) closeLauncher();
    });
    $("#btn-close-settings").addEventListener("click", closeSettings);
    $("#btn-cancel-settings").addEventListener("click", closeSettings);
    $("#btn-save-settings").addEventListener("click", saveSettings);
    $("#btn-refresh-keys").addEventListener("click", loadKeys);
    $("#btn-reset-keys").addEventListener("click", resetKeys);
    $("#settings-modal").addEventListener("click", function (event) {
      if (event.target === $("#settings-modal")) closeSettings();
    });
    var viewerClose = $("#normal-viewer-close");
    if (viewerClose) viewerClose.addEventListener("click", closeNormalViewer);
    var viewerModal = $("#normal-viewer");
    if (viewerModal) viewerModal.addEventListener("click", function (event) {
      if (event.target === viewerModal) closeNormalViewer();
    });
    document.addEventListener("keydown", function (event) {
      if (event.key === "Escape") { closeSettings(); closeDrawer(); closeNormalViewer(); closeLauncher(); closeHistory(); }
    });
    window.addEventListener("resize", fitDrawerCanvas);
  }

  async function init() {
    applyTheme(document.documentElement.getAttribute("data-theme") || "light");
    bind();
    var ok = await authStart();
    if (!ok) { setStatus(null); return; }
    await loadHealth();
    try { await loadConfig(); } catch (error) { toast("配置读取失败：" + error.message, true); }
    try { await restoreSavedSession(); } catch (error) { /* history is optional */ }
    if (state.health && !state.health.provider_ready) {
      addSystem("未配置 Provider。点右上角设置填入 Base URL、模型与 Key 后即可开始。");
    }
    setInterval(loadHealth, 15000);
  }

  document.addEventListener("DOMContentLoaded", init);
})();

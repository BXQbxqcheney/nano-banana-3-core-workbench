# 更新日志

版本唯一真源：`app/__init__.py` 的 `__version__`。

## [0.1.5] - 2026-12-12

### 新增

- **自然语言任务链**：配置「文本模型」后，直接输入「把图中衣服改成红色毛衣，把人像抠出放到图2背景，最后加法线形成 2.5D 并加入法线画廊」这类指令——`POST /api/v1/plan` 由文本模型拆解为步骤 JSON（≤8 步），`POST /api/v1/chain` 顺序执行 provider_edit / cutout / compose / perceive / gallery_2_5d 等动作，上一步结果自动喂给下一步；未配置文本模型自动回退单任务。
- **任务链直达法线画廊**：`gallery_2_5d` 步骤自动写画廊资产（color/normal/depth/heatmap）并追加 `items.json`，画廊页即时出现新样本。
- **实时工作流图谱**：参考谣言识别器的图谱方案新增 `/workflow.html?task=<id>`——任务 SSE 驱动的树状图谱，阶段节点 + 子通道 + 日志 + 进度条，支持平移/缩放/折叠/自包含 HTML 导出；发送消息时 composer 下出现「实时工作流图谱 ▸」直达链接。
- **多图输入 + 缩略图**：附件支持最多 3 张（多选上传，缩略图可逐个移除）；聊天中的输入/输出图像改为缩略图（≤280×220），点击弹出原图查看。

### 测试

- 45 个 pytest 通过（新增 4 个任务链解析测试）；Playwright 验证任务链端到端（3 步执行 + 画廊写入 + 图谱回放）与缩略图尺寸。

## [0.1.4] - 2026-12-11

### 新增

- **故事板文本模型分镜设计**：Provider 新增可选 `text_model`（设置 →「文本模型」，OpenAI 兼容 `/chat/completions`）；配置后故事板先由文本模型按 brief 设计分镜（角色/场景/画风一致、镜头语言变化），输出结构化 JSON，失败自动回退模板拆分；`storyboard.json` 写入 `planner: llm:<模型名>/template`。
- **README 双语重写 + 同输入对照图**：`README.md`（中文）与 `README_EN.md`（英文）按 GitHub 开源标准重写；每个能力一章，配「官方输入 ｜ Nano Banana 3 官方输出 ｜ 本工作台同一输入本地输出」三方对照图（官方示例图 © Google，仅作能力对照，见 NOTICE）。
- **多参考难度升级（加难度案例）**：多参考案例整体重做——官方同 prompt 合影案例的 5 张人物参考改用 **AI 生成的人物肖像**（不同年龄/性别/族裔的正脸棚拍，不使用真人照片、不用背身视角，规避肖像权问题），参考人物身份在合影中全部保留；另新增「三参考异构融合」硬案例——场景海报（Kyoto）+ 人物 + 红 T 恤，要求人物**穿着参考服装站进参考场景并融入海报画风**；实测场景参考放首位可锚定画风，脸/眼镜、服装颜色剪裁、场景与光影全部保真（`compare_multiref_hard.png`）。此前误用的天气卡片（官方 Google 搜索 grounding 示例）已从该章节移除。
- **消融实验章节**：6 组组件消融（本地蒙版合成 0.00% vs 57.7%、背景补全四档耗时/纹理、DSINE vs 梯度回退角度分布、SVG 位图 vs 21 条真实矢量路径、EN→ES 直译 vs 逐词映射 OCR 计数、多参考顺序调色板相似度），全部真实运行数据与指标口径，写入双语 README。
- **完整效果真实对照章节**：对照方法、14 项同输入对照总表、逐案例实测细节、已知差距汇总与计分引用，全部写入双语 README。
- **正式会话撤销**：`POST /api/v1/history/{id}/undo` 删除最后一轮用户消息及其后所有产物；历史面板新增「↶ 撤销上一轮」，撤销后自动重载会话，空会话自动回到新对话。
- **PDF 抽屉**：新增「PDF」chip 与全部入口；上传（≤20 页/50MB）→ 页面缩略图网格 → 单页旋转 90° → 一键「设为底图」继续对话编辑；含页面文本折叠预览。
- **故事板抽屉**：新增「故事板」chip；写 brief、选场景数（4–12）→ 逐场景进度实时回显 → 场景网格 + 「打开 HTML 故事板」（inline）+ 下载 `storyboard.json`；每个场景可「继续编辑」。
- **品牌更名**：产品定名「复刻NanoBanana3核心功能工作台」；对话窗口中助手标签统一为「AI」，不再使用模型名。

### 修复

- **多参考对照案例更正**：天气卡片实为官方「Grounding with Google Search」示例，不是多参考；已改为官方真正的多参考示例（5 人物参考 → "An office group photo of these people…"），官方人物参考未公开，使用项目内 5 张真实人物裁切 + 官方 prompt 原文复现。
- `storyboard.html` 以 `inline` Content-Disposition 下发，浏览器可直接打开；brief/场景文本 HTML 转义，防注入。
- `scene_count` 非法输入回退 6；结果卡片支持 `html` kind 产物。
- 新增 `pytest.ini` 限定 `testpaths=tests`，避免 `release/` 暂存树被误收集导致模块名冲突。

### 测试

- 41 个 pytest 通过（新增 4 个分镜 JSON 解析测试）；Playwright 验证撤销/PDF 抽屉（上传→旋转→设为底图）/故事板抽屉（mock 任务 + 真实历史产物渲染，HTML 4 场景 inline 200）。

## [0.1.3] - 2026-12-11

### 新增

- **历史记录**：`data/history.db` SQLite 持久化会话与消息；左栏时钟入口；刷新/重启自动恢复最近会话；支持删除、重命名、恢复用户附件与助手产物。
- **全部入口 Launcher**：左栏网格按钮，集中工作台 / 新对话 / 历史 / 法线画廊 / API 文档 / 模型状态 / 设置 / `start.cmd`。
- **start.cmd 入口**：顶部与 Launcher 都可下载 `start.cmd`；新增 public `GET /start.cmd`。
- **法线画廊 + 2.5D 模型**：`/gallery/` 8 个样本；颜色/法线/深度三态、线框、自动旋转、缩放按钮/滚轮/缩放至光标。
- **自由光源工作室**：默认 key/fill/rim/front；用户可添加方向光/点光源、开关、颜色、强度、删除；点模型放置点光源，拖动光点移动。
- **工作台感知预览**：perceive 结果内嵌深度热力图 / DSINE 法线 / 深度灰度 / 实例四宫格；「3D 预览」打开 920×620 模态。
- **See-through 动漫分层（实验性）**：NF4 权重从 ModelScope 落地 `models/see-through`，独立 venv；`/api/v1/layers` 新增 `mode=anime`，UI 新增「动漫分层」chip；8GB/512 技术跑通 24 层，1280 干净分层需 12GB+。
- **OCR/文字质量**：补齐 `OCTOBER 14-16` 词间空格；SVG 文字颜色按背景环形采样，白字不再被描边带黑。

### 修复

- 历史面板空会话不显示；`persistMessage` 首次消息自动建 session。
- 3D 画廊窗口压缩到 920×620，光照面板可折叠；缩放速度 0.42 + 按钮。
- 画廊 2.5D 网格按背景深度中位数抬升，减少边缘翘曲。

### 测试

- 35 个 pytest 通过；Playwright 验证画廊/光源/工作台感知/3D 模态/历史恢复；官方案例仍 10/10。

## [0.1.2] - 2026-12-11

### 新增

- **DSINE v02 法线**：官方权重 + 代码放入 `models/dsine`，`/api/v1/perceive` 输出 `normals=dsine`；1024 输入约 0.3–1s，CUDA 不可用/加载失败才回退深度梯度。
- **背景补全升级**：新增 `InpaintBackend`——纯色底 median、渐变底边缘插值、复杂纹理 LaMa ONNX（CPU 512×512）；图层背景不再有 OpenCV 径向伪影。
- **DSINE 本地缓存**：`scripts/install_dsine_cache.py` 把 278MB 权重镜像到 LOCALAPPDATA，冷启动从数分钟降到约 2–3 秒；权重仍以 models 根目录为准。
- **模型状态**：`/api/v1/models` 中 DSINE、LaMa、Unlimited-SVG Q4 标记为 ready。
- **OCR 文案修正**：`OCTOBER14-16` → `OCTOBER 14-16`，只在大写词与数字边界补空格，保留 `A4`/`H264` 等短代号。

### 测试

- 31 个 pytest 通过；layers 案例背景 `background_inpaint=uniform`，perceive 案例 `normals=dsine`；SVG 仍为 `engine=unlimited-svg-q4`，渲染后文字间距正确。

## [0.1.1] - 2026-12-11

### 新增

- **百度 Unlimited-SVG 接入**：官方 `baidu/Unlimited-SVG` 的 Q4_K_M GGUF（1.95GB）+ BF16 mmproj（0.87GB），补丁版 llama.cpp `llama-mtmd-cli` 推理；对象层纯矢量重绘，8GB/CPU 可跑。
- **对象层裁切/贴回**：按 alpha bbox 裁切 2048 灰底输入，移除模型输出的白色底板，再按 `translate/scale` 放回原位置；避免遮住背景层。
- **模型目录迁移**：所有权重集中到 models 根目录；`model_paths.py` 固定子目录 + `NB_MODELS_DIR` 覆盖；`download_weights.py` 只写固定路径。
- **CLI 安装脚本**：`scripts/install_svg_cli.py` 处理 Windows 对 G: 盘未签名 exe 的 WinError 5（镜像到 LOCALAPPDATA，权重仍在 G:）。
- **UI**：SVG chip 默认启用 `use_unlimited_svg`；进度提示 Q4 CPU 约 1–3 分钟/对象。

### 修复

- `save_config` 改用校验后的 `Path.write_text`，消除 Mimosa 对 `open()` 路径穿越的静态告警。
- `/api/v1/edit` 新增 `background_match`：按蒙版内背景中位数平移 Provider 裁剪底色，消除文字替换/贴纸插入的矩形接缝。
- 官方案例 text 蒙版加宽、multiturn 第二步改为右上角区域蒙版 + 裁剪编辑，避免长文案被裁切/星星位置漂移。

### 测试

- 28 个 pytest 通过；官方案例复跑 **10/10**；SVG 案例 `engine=unlimited-svg-q4`、warnings=[]。

## [0.1.0] - 2026-12-10

首个可运行版本：单一大工作台的本地优先图像工作台（对标 Nano Banana 3）。

### 新增

- **单工作台 UI**：对话流 + 底部 composer + 工具抽屉；抠图/精准编辑/点选对象/图层/SVG/感知/试穿 chips，不跳页。
- **Provider 接入**：OpenAI 兼容生图/编辑；Agnes `generations_extra_body` 实测；多参考图；多 Key Least-Used 轮询、429 冷却、401/403 失效标记。
- **请求闸门**：全局并发上限 20；每 20 次请求休息 60 秒。
- **精准编辑**：本地蒙版 → Provider 编辑 → 本地合成；蒙版外 diff=0；羽化/收缩/色彩匹配开关。
- **点选对象**：SAM ViT-B 点提示；SAM box 提示。
- **文本目标分割**：GroundingDINO + SAM；多对象 cutout/overlay/detections.json。
- **透明/抠图**：BiRefNet General；RGBA PNG、alpha 精修。
- **照片图层拆解**：DINO+SAM+OCR；背景 + 对象 + 文字层；补充背景、layers.json。
- **分层 SVG**：i2svg/t2svg；嵌入位图层 + OCR 真实 `<text>`；可下载 SVG。
- **稠密感知**：Depth Anything V2 Small 深度、SAM 实例、深度推导法线。
- **虚拟试穿**：Provider 参考图模式（人像+服装）。
- **故事板**：逐场景生图 + 自包含 HTML + JSON。
- **PDF**：PyMuPDF 上传/渲染页面/文本元数据。
- **安全**：startup token/session/CSRF/Origin；Key 掩码；SVG 白名单清洗；路径/上传限制；模型权重不入库。
- **测试**：23 个 pytest；浏览器 E2E（文生图、点选编辑、图层、SVG、感知）；官方案例 8/10。

### 已知限制

- Agnes 免费档 429（实名认证/RPM）会阻塞文字本地化与多轮案例。
- SAM ViT-B 而非 SAM2；RapidOCR 而非 PaddleOCR；OpenCV Telea 而非 LaMa；未接百度 Unlimited-SVG/See-through/DSINE/本地 CatVTON。
- 4GB 档未实机 gate；正式 session 持久化、PDF/故事板 UI 抽屉待补。

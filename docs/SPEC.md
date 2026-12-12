# SPEC — 复刻NanoBanana3核心功能工作台（本地优先混合工作台）

> 版本：1.0.2-draft ｜ 日期：2026-12-10 ｜ 状态：已按两轮独立审核意见修订，待复审 + 用户审核
> 代码许可：AGPL-3.0-or-later ｜ 模型权重：按各自许可，默认非商用，统一鸣谢
> 参考项目：`gpt-image-2.6-复刻`（只读，仅参考 UI 与开源交付形式）
> 目标硬件：RTX 4060 8GB 为主；4GB 显存可用基础功能
> 项目宣言（拟入 README）：“把 Nano Banana 3 的精准编辑工作流，做成人人都能在本地跑起来的开源工作台。”——白小谦

> **实施状态（2026-12-11）**：项目位于本仓库，权重位于 `models/`（或 `NB_MODELS_DIR`）。百度 Unlimited-SVG 采用官方权重 Q4_K_M GGUF + 补丁版 llama.cpp，已接入 `/api/v1/svg`；DSINE v02 法线、LaMa/median/edge 背景补全已接入。官方案例复跑 10/10，SVG 案例 `engine=unlimited-svg-q4`，perceive 案例 `normals=dsine`。本 Spec 中标注“待实测/未接入”的对应条目以本条为准。

---

## 0. 修订说明（v1.0.2）

v1.0.2 针对复审 R1–R18 继续收口：认证握手、F10 `action`、SessionTurnRequest/DELETE、PDF 页面变换 API、F09 禁止 4K/upscale、模型 `unverified/blocked` 状态与手动校验、See-through 条件许可、`@font-face`/CSP、4GB 分辨率统一、全图 mask 裁回、`n=1`、移除 thinking_level、低置信度文字语义、复用冒烟前移 M0、8GB 测试强制化、错误码补全。

v1.0.1 针对首轮独立审核的 10 项阻断、18 项重要、6 项建议做了修订，重点：

1. 补齐 API/SSE/任务契约、鉴权/CSRF/Origin/Host、错误映射与契约测试。
2. 补齐 F07/F08/F09/F10/F19 的管线、API 与里程碑。
3. 重做 4GB/8GB 峰值显存预算与实机 gate；修正 Unlimited-SVG、BiRefNet-lite、See-through/Windows 结论。
4. 补 `models/manifest.json` 与下载器状态机（repo/revision/sha256/磁盘/断点/许可）。
5. 明确 v1 只实现 OpenAI 兼容网关，不实现官方 NB3 Interactions/GenerateContent；补能力对齐表与真实探针 gate。
6. 强化 SVG 解析/清洗/CSP 与 XSS payload 测试。
7. 统一定义“蒙版外 diff=0”（最终 alpha=0 的区域逐像素相等）。
8. 许可分三层：代码 AGPL、权重各自许可、训练数据限制；逐模型 `commercial_use`。
9. 补区域编辑 Transform/alpha/软蒙版/多图选择/偏离检测契约。
10. 把独立测试闭环、版本单点、交付前确认、对话内 Spec 审批、复用实测、部署授权红线写进 M9 gate。

---

## 1. 产品调研简报

### 1.1 官方对象

Nano Banana 3（模型 ID `gemini-nano-banana-3`）于 2026-12-08 发布，是 Google Gemini Image 家族当前旗舰，已 GA，走 global 端点。官方能力分三层：

| 层级 | 官方新能力 | 官方改进 |
|---|---|---|
| 模型 API | 原生 alpha 透明、图层拆解、对象分割、可提示稠密视觉感知、分层 SVG、二值蒙版、直接放大、8K、自定义尺寸、14 参考图、视频/PDF 输入、Interactions 多轮、Search/Image Search grounding、Thinking | 多轮/产品/角色一致性、文字渲染与本地化、画质与真实世界知识、14 种比例 |
| Gemini App | 模板/灵感画廊、自定义风格 + @mention、批量 4/10 张、画布对象级编辑、透明背景 | 角色一致性、文字/品牌控制、画质 |
| 企业/计费 | Batch、Off-peak、Provisioned Throughput、隐式上下文缓存、C2PA/SynthID | 1K/2K/4K/8K 按档计价 |

**官方 API 形态**：Interactions API 与 GenerateContent API；官方模型页明确不支持 Chat Completions API。二值蒙版要求无损 PNG、同尺寸、>127 阈值、底图不透明、每轮最多 1 mask + 1 base、≤2K。透明输出要求 `background=transparent` + PNG。分层 SVG 通过 `image_config.task` 的 `svg_layering`/`SVG_LAYERING` 触发；官方文档对大小写与客户端超时存在差异（Cloud 文档写 `SVG_LAYERING` 且建议 ≥300s，Gemini API 示例写 `svg_layering`），**以实际 SDK 枚举与端点为准**；v1 不直接调用官方 API，仅作能力参照。对象分割/稠密感知在 v1beta 上。

### 1.2 竞品与差异化

- 官方 NB3 是闭源 API，按张计费，无免费档；本项目不复刻其模型权重，而是复刻“工作流”。
- 开源界缺少“本地精准锁定 + OpenAI 兼容生成式编辑 + 本地分层/SVG/感知”一体化工作台；多数工具只做单点。
- **差异化**：
  1. 本地优先：除 OpenAI 兼容生图/编辑外，全部本地模型。
  2. 精准锁定：本地蒙版/分割决定“改哪里”，API 只负责“改成什么”，本地合成保证蒙版外像素不变。
  3. 8GB 可跑；4GB 基础功能；按任务分档，不强行塞大模型。
  4. 分层与 SVG：照片/动漫双管线 + 百度 Unlimited-SVG + OCR 文字层。
  5. 开源交付：FastAPI + 静态单页 + 本地 REST/SSE + 多 Key 池 + 测试 + AGPL。

### 1.3 关键结论与 v1 边界

- **v1 只实现 OpenAI 兼容网关**（`/images/generations`、`/images/edits`），不实现官方 NB3 Interactions/GenerateContent。官方 NB3 参数只作为“能力参照”，不能假设网关支持。
- **API 只做生成式画图**：文生图、参考图生图、编辑；本地不做通用生成式改图。
- **本地只做最擅长的环节**：分割、抠图、深度、OCR、补全、分层、矢量化、合成、试穿、PDF、故事板编排。
- **4GB 边界**：只保证轻量模型；See-through、CatVTON、Baidu Unlimited-SVG、Qwen3-4B 需要 8GB 档（部分需 12GB，见 §5）。
- **许可**：默认非商用；LaMa/Depth Pro 2/DSINE/CatVTON 等按非商用条款使用，权重不入库、不打进发布包。

### 1.4 官方能力 vs v1 网关对齐表

| 能力 | 官方 NB3 | v1 OpenAI 网关映射 | 本地回退/说明 |
|---|---|---|---|
| 文生图 | Interactions / GenerateContent | `/images/generations` + prompt | 网关不支持则不可用 |
| 参考图生图 | 多图 input（≤14） | `/images/edits` 或 `extra_body.image`；能力由探针决定 | 仅 1 张时降级为 prompt 描述 + 本地拼图 |
| 二值蒙版编辑 | base_image + mask，≤2K | 若网关支持 mask 则直传；否则裁剪 + 本地合成 | 本地蒙版是最终裁切依据 |
| 软蒙版/涂鸦 | 标注图 + prompt | 若网关支持多图则附标注图；否则干净裁剪 + prompt | 本地掩码合成 |
| 透明背景 | `background=transparent` | 多数网关不支持 alpha | 本地 BiRefNet 二次抠图 |
| 图层拆解 | 提示词驱动，1 背景 + 3–6 前景 | 网关不支持 | 本地照片/动漫管线 |
| 对象分割 | v1beta `background=transparent` + 目标描述 | 网关可能支持“抠图”类编辑 | 本地 BiRefNet/SAM 2 |
| 稠密感知 | 深度/实例/法线 RGB 图 | 网关不支持 | 本地 Depth Pro 2/DA-V2-S/DSINE |
| 分层 SVG | `svg_layering`/`SVG_LAYERING`（官方文档大小写有差异） | 网关不支持 | 本地分层 + 百度 Unlimited-SVG |
| 直接放大 | `task=upscale` 2K/4K/8K | 网关可能支持尺寸参数 | **v1 不做 F06**；F09 只做原生尺寸 |
| 多轮 | `previous_interaction_id` | 网关无状态 | 本地 Session + 上一轮 composite 作为 base |
| 思考过程 | thought images/summaries | 网关不返回 | F18 只做本地进度日志 |
| 联网生图 | Google Search/Image Search | 网关可能不支持 | **v1 不做 F15** |
| 尺寸 | 1K/2K/4K/8K、14 比例、自定义 W×H | 由网关声明 | F09 仅原生 1K/2K；不做 4K/8K/upScale（F06 不做） |
| 人物护栏 | person_generation / prominent_people | 网关可能不支持 | 设置项仅透传，不承诺 |

**Provider 探针是 M0 gate**：用用户真实 Key 跑 `scripts/probe_provider.py`，把支持的能力/尺寸/错误/限流写回 `data/provider_caps.json`；探针未通过前不进入功能编码。

---

## 2. 需求与边界

### 2.1 纳入范围

| ID | 功能 | 实现归属 | 里程碑 | 优先级 |
|---|---|---|---|---|
| F01 | 透明背景 / 抠图（文生透明 + 上传抠图；二次抠图） | API 生图 + 本地 BiRefNet | M3 | P0 |
| F02 | 图层拆解（照片 / 动漫双管线） | 本地 | M5 | P0 |
| F03 | 分层 SVG（T2SVG + I2SVG；百度 Unlimited-SVG） | API 生图 + 本地方案 | M6 | P0 |
| F04 | 二值蒙版精准编辑 | 本地蒙版 + API 编辑 + 本地合成 | M4 | P0 |
| F05 | 软蒙版 / 涂鸦 / 对象级编辑 | 本地标注/分割 + API 编辑 + 本地合成 | M4 | P0 |
| F07 | 多轮会话编辑（本地上下文） | 本地会话 + API 编辑 + 本地合成 | M4 | P1 |
| F08 | 多参考图合成（≤ 网关能力） | API 生图 + 本地参考图预处理 | M8 | P1 |
| F09 | 分辨率 / 比例 / 自定义尺寸（不做放大） | API 参数 + 本地归一化 | M8 | P1 |
| F10 | 文字 / HEX 颜色 / 字体 / 本地化 | API 编辑 + 本地 OCR/颜色/字体匹配 | M8 | P1 |
| F16 | 对象分割（单/多对象） | 本地 GroundingDINO/Florence-2 + SAM 2 + BiRefNet | M3 | P0 |
| F17 | 稠密视觉感知（实例分割/深度/法线） | 本地 SAM 2 + Depth Pro 2/DA-V2-S + DSINE | M7 | P1 |
| F18 | 进度日志 / 阶段可视化 | 本地 | M7 | P1 |
| F19 | 透明 PNG 编辑保 alpha | API 编辑 + 本地抠图/合成 | M3 | P1 |
| F20 | 虚拟试穿（API 参考图 + 本地 CatVTON） | API + 本地 | M8 | P2 |
| F21 | 图文混排 / 故事板（完整版） | 本地 LLM + API 生图 | M8 | P2 |
| F22 | PDF 输入（完整版） | 本地 PyMuPDF | M8 | P2 |

### 2.2 不纳入范围

| 项 | 原因 |
|---|---|
| F06 直接放大 2K/4K/8K | 用户决定不做；F09 只做原生尺寸 |
| F11 风格工坊 / @mention | 用户决定不做 |
| F12 批量生成 4/10 张 | 用户未保留 |
| F13 模板 / 灵感画廊 | 用户决定不做 |
| F14 视频转图 | 用户未保留 |
| F15 联网生图 / Search grounding | 用户未保留；完全本地下成本/合规高 |
| 官方 NB3 Interactions/GenerateContent 适配 | v1 只做 OpenAI 兼容网关；官方参数仅作能力参照 |
| Thinking / thought images / thought summaries | F18 只做进度日志；不实现思考图/VLM 摘要 |
| 8K / 直接 upscale / 4K 放大 | F06 不做 |
| 本地文生图 / 本地通用生成式改图 | 本地模型只做专用环节，不独立画图 |
| SynthID/C2PA 去除 | 合规禁止；API 输出标识保留 |

### 2.3 用户已确认的关键决策

1. API 承担生图与编辑；本地精准锁定 + 合成回原图。
2. 本地模型只做最擅长的事，不独立画图。
3. 8GB 为主，4GB 基础功能。
4. F02 用户选择照片/动漫方案。
5. F03 先分层，再用百度 Unlimited-SVG。
6. F18 只做进度日志。
7. F20 API 参考图 + 本地 CatVTON 两者都做。
8. F21/F22 完整版。
9. F17 法线用 DSINE（非商用）。
10. 模型下载 ModelScope 优先 + HF 兜底。
11. 非商用；统一鸣谢。

### 2.4 非功能需求

| 维度 | 要求 |
|---|---|
| 安全 | 默认 127.0.0.1；启动令牌 + HttpOnly Cookie；Origin/Host 校验；CORS 默认关闭；CSRF；Key 不落前端；SVG 白名单清洗；路径穿越/SSRF/上传炸弹防护 |
| 性能 | 4GB 基础任务 P50 ≤ 30s（抠图/分割小图）；8GB See-through 768 ≤ 5min；SSE 首事件 ≤ 1s；模型加载 ≤ 90s（目标，实机校准） |
| 可靠性 | 任务可取消；TTL 清理；断点续传；SSE 断线降级轮询；OOM 捕获与模型卸载；重启后任务标记失败/可恢复 |
| 兼容 | Windows 10/11 优先；Python 3.10–3.12；CUDA 12.x；中文路径/空格/长路径测试 |
| 隐私 | 默认本地处理；调用 API 时提示图片将发送到用户端点；不收集遥测 |
| 许可 | 代码 AGPL-3.0-or-later；权重各自许可；默认非商用；NOTICE 分层列明 |

### 2.5 Provider 能力契约

```json
{
  "base_url": "https://api.example.com/v1",
  "model": "image-model",
  "edit_style": "edits_multipart",
  "capabilities": {
    "t2i": true,
    "edit": true,
    "mask": false,
    "multi_reference": false,
    "max_reference_images": 1,
    "sizes": ["1024x1024", "1024x1536", "1536x1024"],
    "aspect_ratios": ["1:1", "3:2", "2:3"],
    "response_formats": ["b64_json", "url"],
    "max_image_mb": 20
  },
  "probed_at": "2026-12-10T00:00:00Z",
  "probe_version": 1
}
```

- 探针调用真实端点，记录能力、错误、限流；不通过的能力在前端禁用并给出原因。
- 探针结果可手动覆盖（设置页），必须标注“未验证”。

---

## 3. 用户流程与 UI

### 3.1 单一大工作台（用户 2026-12-10 指示）

**不做工作区/标签页切换**；整个产品是一个对话式工作台：

- 中央：对话流 + 画布。上传图、生成图、编辑结果、图层/SVG/感知结果都作为消息卡片进入同一条对话。
- 底部：一个 composer（输入框 + 附件 + 工具 chips + 发送）。像直接与 Nano Banana 对话。
- 工具 chips：抠图、精准编辑、点选对象、图层、SVG、感知、试穿；点击后在 composer 上方打开工具抽屉/浮层，**不跳页**。
- 结果卡片：图片、阶段/耗时、下载、继续编辑、对比拉杆。
- 侧栏只保留品牌、新建对话、状态、主题、设置；不再有 7 个工作区导航。

| 能力 | 在原多工作区中的位置 | 单工作台呈现 |
|---|---|---|
| F01 透明/抠图、F19 | 透明素材 | composer chip「抠图」+ 结果卡片 |
| F04/F05/F07 | 精准编辑 | chip「精准编辑」「点选对象」+ 蒙版抽屉 + 对话继续编辑 |
| F02 图层 | 图层工坊 | chip「图层」+ 图层抽屉/结果卡片 |
| F03 SVG | SVG 工坊 | chip「SVG」+ SVG 抽屉/结果卡片 |
| F16/F17 | 感知分析 | chip「感知」+ 结果卡片 |
| F20 | 试穿工坊 | chip「试穿」+ 结果卡片 |
| F08/F09/F10/F21/F22 | 生成台 | 默认 composer 参数/附件/故事板/PDF 抽屉 |

### 3.2 页面结构

- 左侧极窄 rail：品牌、新建对话、服务状态、主题切换、设置。
- 中央对话流：用户消息（文字 + 附件缩略图）、助手消息（结果图/阶段/操作）、工具抽屉。
- 底部 composer：多行提示词、附件、工具 chips、发送；支持 Enter 发送、Shift+Enter 换行。
- 设置弹层：API 端点/Key/模型/编辑风格/代理/并发；本地模型档位/下载/路径；许可与鸣谢。
- 移动端：rail 收成顶栏；对话全宽；composer 固定底部；触控目标 ≥ 44px；输入 16px。

### 3.3 首启与状态设计

- **Onboarding**：选择档位（自动/4GB/8GB）→ 配置 API 端点/Key → 跑探针 → 下载必需模型 → 进入工作台。
- **模型下载管理器**：总大小、已下载、速度、暂停/继续/取消、磁盘不足提示、许可确认。
- **错误/空态**：每个工作区有占位说明、错误 toast + 重试、取消确认、未保存离开提示。
- **成本/耗时**：无统一价格 API；显示“预计耗时”和“本次将调用 N 次 API”，不虚构金额。
- **草稿恢复**：localStorage 保存最近参数/蒙版/会话 id；刷新可恢复 UI 状态（任务状态以服务端为准）。

### 3.4 关键交互

1. **区域编辑**：画蒙版或点选对象 → 选择“API 编辑” → 填提示词 → 生成 → 拉杆对比 → 接受/重试 → 合成回原图。
2. **图层拆解**：上传 → 选“照片/动漫” → 自动预分割 → 勾选层 → 生成图层栈 → 显隐/排序/导出。
3. **SVG**：上传或提示词 → 分层 → 生成 SVG → 文本/图层列表 → 改文字/字体/颜色 → 导出。
4. **透明**：生成或上传 → 自动抠图 → 边缘精修 → 棋盘格预览 → 导出 PNG。
5. **感知**：上传 → 勾选深度/实例/法线 → 生成 → 图层开关/导出。
6. **试穿**：人像 + 服装 → API 模式或 CatVTON → 结果对比 → 导出。
7. **故事板**：主题/参考 → 本地 LLM 生成场景 JSON → 逐场景 API 生图 → 图文混排 → 导出。
8. **PDF**：上传 → 页面缩略图 → 选页 → 作为参考/故事板素材 → 导出。

---

## 4. 技术架构

### 4.1 总体结构

```
Browser（static/，无构建；启动令牌 Cookie）
   │ fetch / SSE
   ▼
FastAPI（app/，单 worker）
   ├── Auth/CSRF/Origin 中间件
   ├── ProviderAdapter（OpenAI 兼容生图/编辑）
   ├── KeyPool（Least-Used / 429 冷却 / 失效标记）
   ├── TaskManager（异步任务 / SSE / 取消 / TTL）
   ├── ModelManager（注册表 / 下载 / 校验 / VRAM 分档 / 懒加载 / GPU 锁）
   ├── Pipelines
   │     ├── matting（BiRefNet）
   │     ├── segment（GroundingDINO/Florence-2 + SAM 2）
   │     ├── depth（Depth Pro 2 / Depth Anything V2 Small）
   │     ├── normals（DSINE）
   │     ├── layers_photo（深度 + 分割 + 抠图 + LaMa + OCR）
   │     ├── layers_anime（See-through）
   │     ├── svg（百度 Unlimited-SVG + OCR + 组装）
   │     ├── composite（色彩匹配 + seamlessClone + 羽化）
   │     ├── tryon（CatVTON）
   │     ├── storyboard（Qwen3-4B）
   │     └── pdf（PyMuPDF）
   ├── Storage（SQLite WAL + data/tasks、data/uploads、data/cache）
   └── Config（config.yaml + 网页设置热更新）
```

### 4.2 运行档位与峰值显存预算

> 数值为“目标/估算”，M2 实机 gate 必须写入实测；未达标则降档或禁用。

| 档位 | 显存 | 可用管线 | 明确禁用 |
|---|---|---|---|
| 4GB 基础 | ≤ 4GB | BiRefNet-lite（512/768 + tiling）、SAM 2 tiny/MobileSAM、DA-V2-S、PaddleOCR、LaMa、vtracer、PyMuPDF、OpenCV 合成 | See-through、CatVTON、Baidu Unlimited-SVG、Qwen3-4B、Depth Pro 2、DSINE |
| 8GB 主力 | 6–8GB | BiRefNet、SAM 2 small、Depth Pro 2（视峰值）、See-through 768 NF4、Baidu Unlimited-SVG Q4+offload（待实测）、CatVTON、Qwen3-4B | 8K/upscale、See-through 1280 全精度 |
| 12GB+ 可选 | ≥12GB | See-through 1024/1280、Unlimited-SVG BF16/12GB、Depth Pro 2 舒适 | — |

**峰值预算表（目标值，需实测）**：

| 管线 | 4GB 默认 | 8GB 默认 | 备注 |
|---|---|---|---|
| BiRefNet 抠图 | 512–768 输入，峰值 ≤3.2GB | 1024 输入，峰值 ≤5GB | 4GB 开 tiling；1024 标“可选/需实测” |
| SAM 2 分割 | tiny，≤2GB | small，≤4GB | 自动掩码点数降低 |
| Depth Pro 2 | 不可用 | S，≤6GB（待实测） | 4GB 用 DA-V2-S |
| DA-V2-S | ≤1GB | ≤1GB | 4GB 默认 |
| DSINE | 不可用 | ≤5GB（待实测） | 4GB 用深度推导 |
| LaMa | ≤1.5GB | ≤2GB | 208MB 权重 |
| PaddleOCR | CPU/≤1GB | GPU/≤2GB | 4GB 用 mobile |
| See-through | 禁用 | 768 NF4，峰值 ≤8GB（待实测） | 1024 可选；失败回退 block-swap/提示 12GB |
| Unlimited-SVG | 禁用 | Q4 + offload + 768 输入，标“待实测” | 默认 12GB；8GB 强制 vtracer 回退 |
| CatVTON | 禁用 | 512–768，峰值 ≤8GB（待实测） | 4GB 用 API 模式 |
| Qwen3-4B GGUF Q4 | 禁用 | ≤5GB（待实测） | 与视觉模型顺序加载 |

### 4.3 GPU 状态机、队列与锁

```
GPU 状态：idle → loading → running → unloading → idle
                   └→ error（清理后回 idle）
```

- **单 worker**：uvicorn `--workers 1`；禁止多进程同时占 GPU。
- **文件锁**：`data/gpu.lock`（跨进程兜底），启动时获取；异常退出自动清理。
- **队列**：FIFO + 优先级（交互式编辑 > 批量管线）；队列位置/预计等待通过 SSE 返回。
- **取消检查点**：模型加载前、每阶段前后、图片生成循环内；取消后卸载模型/清理临时文件。
- **OOM**：捕获 `CUDA out of memory`/`RuntimeError`，清空缓存、卸载模型、降档重试一次（可配置），仍失败返回 `vram_insufficient`。
- **重启恢复**：运行中任务标记 `failed`（`reason=server_restart`），不自动重跑；已完成任务保留 TTL。
- **模型加载中取消**：中断加载线程/释放句柄；下一次任务重新加载。

### 4.4 技术栈与版本

| 层 | 选型 | 备注 |
|---|---|---|
| 后端 | Python 3.10–3.12、FastAPI、uvicorn、httpx、pydantic | 锁定版本，见 `requirements.txt` |
| 图像 | Pillow、numpy、opencv-python-headless | Pillow 设 `MAX_IMAGE_PIXELS` |
| 本地推理 | onnxruntime、torch（CUDA 12.x）、transformers、diffusers、accelerate | Windows 下 bitsandbytes/NF4 需实机验证 |
| 模型管理 | huggingface_hub、modelscope、httpx/aria2 | 断点续传、校验、原子 rename |
| OCR | PaddleOCR（可选依赖） | PaddlePaddle 安装重；4GB 用 mobile |
| SVG | 百度 Unlimited-SVG（Transformers/vLLM/GGUF）、vtracer、lxml/defusedxml | 8GB 量化；12GB BF16 |
| PDF | PyMuPDF | AGPL；与项目 AGPL 兼容 |
| LLM | Qwen3-4B-Instruct GGUF Q4（llama.cpp/Transformers） | 8GB；4GB 模板模式 |
| 前端 | 原生 HTML/CSS/JS、Lucide 内联 SVG、SSE、localStorage | 无构建、无 CDN |
| 测试 | pytest、httpx MockTransport、Playwright | 含 XSS/路径/契约测试 |

**Windows 专项**：bitsandbytes NF4 在原生 Windows 可能不可用；M2 gate 验证，失败则 See-through 走 block-swap 或 WSL2 文档；`xformers/triton` 不作为硬依赖。

### 4.5 持久化

- **SQLite（WAL）**：`data/app.db`；表 `tasks`、`artifacts`、`sessions`、`turns`、`models`、`pdf_docs`、`storyboards`、`settings`。
- **事件日志**：`task_events` 追加表（seq、event、data、created_at），避免 Task 内嵌无限增长；提供分页。
- **产物**：文件落 `data/tasks/<task_id>/`，数据库只存元数据。
- **TTL**：完成任务默认 24h 清理产物；数据库保留 7 天（可配）。取消/失败任务 1h 清理。
- **原子写**：先写 `.tmp` 再 `os.replace`；SQLite 事务。
- **provenance**：记录模型 id/版本/hash、provider request id、prompt、参数、耗时、输入图 hash；不记录 Key。

---

## 5. 本地模型矩阵

### 5.1 资源预算表

| 任务 | 模型 | 参数/权重 | 4GB | 8GB | 许可（代码/权重/数据） | commercial_use |
|---|---|---|---|---|---|---|
| 抠图 | BiRefNet-general/matting | ~220M / 0.2–0.9GB | lite 512–768 | general/matting 1024 | MIT / MIT / 公开数据 | 是 |
| 文本检测 | GroundingDINO | ~170M / 0.7GB | 可选 | 是 | Apache 2.0 / Apache 2.0 | 是 |
| 通用检测/描述 | Florence-2-base | ~0.23B / 0.5GB | 是 | 是 | MIT / MIT | 是 |
| 分割 | SAM 2 tiny/small | 38M/46M / 0.2–0.5GB | tiny | small | Apache 2.0 / Apache 2.0 | 是 |
| 深度 | Depth Pro 2 S | 待补 / 待补 | 否 | 待实测 | Apple 研究许可 / Apple | 否 |
| 深度 | Depth Anything V2 Small | 24.8M / 0.1GB | 是 | 是 | Apache 2.0 / Apache 2.0 | 是 |
| 法线 | DSINE | 待补 / 待补 | 否 | 待实测 | Imperial 非商用 | 否 |
| 补全 | LaMa | 52M / 208MB | 是 | 是 | Apache 2.0 代码 / Places2 非商用 | 否（权重） |
| OCR | PaddleOCR mobile/server | 轻量 / 0.1–0.3GB | mobile | server/mobile | Apache 2.0 | 是 |
| 动漫分层 | See-through | SDXL/NF4 多模型 | 否 | 768 NF4 待实测 | Apache 2.0 代码 / OpenRAIL++/RAIL-M 权重 | conditional（可商用但附使用限制；默认建议非商用） |
| SVG | 百度 Unlimited-SVG | 3.34B MoE / BF16 6.7GB；Q8 ~3.1GB | 否 | Q4+offload 待实测 | MIT / MIT | 是 |
| 试穿 | CatVTON | 899M / ~2GB | 否 | ~8GB 待实测 | CC BY-NC-SA | 否 |
| LLM | Qwen3-4B-Instruct GGUF Q4 | 4B / ~2.5GB | 否 | 待实测 | Apache 2.0 | 是 |
| PDF | PyMuPDF | — | 是 | 是 | AGPL-3.0 | 是（AGPL） |

> `待补` 项由 M2 实机 gate 补齐（参数量、权重体积、峰值 VRAM、输入分辨率、精度、runtime）。`commercial_use` 取值：`true`（可商用）、`false`（非商用/研究）、`conditional`（可商用但附使用限制，如 OpenRAIL++）；非 `true` 模型下载前必须展示许可并让用户确认。

### 5.2 模型注册表与下载器

**`models/manifest.json` 条目**：

```json
{
  "id": "birefnet-general",
  "task": "matting",
  "display_name": "BiRefNet General",
  "tier": "4g",
  "runtime": "onnx",
  "params": "~220M",
  "weights_mb": 900,
  "vram_peak_mb": {"768": 3200, "1024": 5000},
  "license": "MIT",
  "license_url": "https://github.com/ZhengPeng7/BiRefNet/blob/main/LICENSE",
  "commercial_use": true,
  "requires_acceptance": false,
  "files": [
    {"name": "model.onnx", "size": 0, "sha256": "待补"}
  ],
  "sources": [
    {"provider": "modelscope", "repo": "待补", "revision": "待补"},
    {"provider": "huggingface", "repo": "待补", "revision": "待补"}
  ]
}
```

> 以上为字段结构示例。M0 必须填入真实 `repo/revision/file/size/sha256/license_url`；含 `待补`/`size=0` 的条目**不得进入 `ready`**，只能停在 `unverified`/`blocked`，避免“占位值被当成已校验”。

**下载器状态机**：

```
pending → downloading → verifying → ready
                 │             ├→ unverified（SHA 缺失/手动放置未校验；默认不可用）
                 │             └→ failed（SHA 不匹配/网络/磁盘；可重试）
                 └→ blocked（许可未接受 / host 不在白名单）
```

- **状态语义**：
  - `ready`：文件齐全、大小与 SHA256 校验通过。
  - `unverified`：SHA256 缺失或手动放置未校验；**默认拒绝加载**；仅用户显式 `override=true` 并二次确认后可用，UI 持续显示风险标记。
  - `failed`：校验失败/下载失败；可重试；SHA 不匹配必须删除坏文件后重下。
  - `blocked`：许可未接受或下载 host 不在 allowlist；不可加载。
- 磁盘预检：所需空间 ×1.2；不足则拒绝并提示。
- `.part` 临时文件 + Range 续传 + 原子 rename；并发锁（同模型只允许一个下载）。
- **下载安全**：仅 HTTPS；host allowlist（ModelScope/HuggingFace 官方域名及 CDN）；重定向逐跳校验；拒绝私网/环回/保留地址；归档（zip/tar）解压前校验条目路径，拒绝 `../`/绝对路径/符号链接；限制解压后总大小。
- 源降级：ModelScope → HuggingFace → 用户手动放置；记录实际源。
- **手动放置**：文件放入 `models/<id>/` 后必须按 manifest 校验 SHA256；缺失/不匹配进入 `unverified/failed`，不得静默 ready。
- 进度：SSE/轮询；支持暂停/继续/取消；失败可恢复。
- 许可：`requires_acceptance=true` 时先展示 license_url 与 `commercial_use`，用户确认后写入 `data/model_acceptance.json`。
- 不打包权重；`.gitignore` 排除 `models/`。

### 5.3 许可分层

| 层 | 说明 |
|---|---|
| 代码 | 项目代码 AGPL-3.0-or-later |
| 权重 | 各模型权重许可独立；See-through 代码 Apache-2.0，权重继承 OpenRAIL++/RAIL-M（**可商用但附使用限制**，默认建议非商用；`commercial_use=conditional`）；LaMa 代码 Apache-2.0，权重/Places2 训练数据非商用；Depth Pro 2 Apple 研究许可；DSINE Imperial 非商用；CatVTON CC BY-NC-SA；DA-V2 Base/Large/Giant CC-BY-NC-4.0（仅 Small 为 Apache） |
| 训练数据 | 部分模型训练数据有额外限制（Places2 等），不因代码许可而消失 |

- README/NOTICE 分三层写；每个模型在 UI 显示许可与 `commercial_use`。
- 项目默认非商用；AGPL 代码本身不限制第三方商用，但随附权重可能限制；商用需自行替换可商用模型。
- 不删除/遮挡 API 输出的 SynthID/C2PA 标识。

### 5.4 档位 gate

- 启动检测：`nvidia-smi`/torch 读 VRAM、RAM、磁盘；用户可手动覆盖档位。
- 任务前检查：模型 `tier`、峰值预算、磁盘；不足则拒绝并给可读建议（降档/换模型/需 8GB）。
- M2 实机 gate：4GB 与 8GB 各跑一遍矩阵，记录峰值/耗时；未达标模型标 `experimental` 或禁用。

---

## 6. 核心管线

### 6.1 ProviderAdapter（OpenAI 兼容）

**支持形态**：

| edit_style | 生成 | 编辑 | 参考图 |
|---|---|---|---|
| `edits_multipart` | `/images/generations` | `/images/edits` multipart（image + mask + prompt） | image/mask |
| `generations_extra_body` | `/images/generations` + `extra_body.image` | 同左 | Data URI |
| `generations_image_field` | `/images/generations` + 顶层 `image` 数组 | 同左 | 顶层 image |

- 统一返回：`{images: [bytes/url], meta: {model, size, elapsed, request_id}}`。
- Key 池：Least-Used；429 指数冷却 60s→15min；401/403 标记失效；5xx 重试；全部不可用返回 503 `all_keys_cooldown` + 最早恢复时间。
- **URL 返回安全**：对 provider 返回的 URL 同样执行 http/https、DNS 全记录、私网/环回/保留地址拒绝、逐跳重定向校验、超时/大小限制；默认优先 `b64_json`，URL 仅作兜底。
- **探针**：`scripts/probe_provider.py` 测 T2I/编辑/蒙版/多参考/尺寸/返回格式/错误码；写 `data/provider_caps.json`；未验证能力前端禁用。
- **官方 vs 网关**：见 §1.4；v1 不实现官方 Interactions；官方参数只作映射参考。

### 6.2 区域编辑（F04/F05/F07）

**目标**：本地决定“改哪里”，API 决定“改成什么”，最终 alpha=0 的区域逐像素等于原图。

**Transform 契约**：

```json
{
  "original": {"w": 1024, "h": 1024},
  "crop": {"x": 128, "y": 96, "w": 640, "h": 512, "padding": 32},
  "resize": {"scale_x": 1.0, "scale_y": 1.0, "mode": "bilinear"},
  "provider_output": {"w": 640, "h": 512, "normalized": "crop|pad|stretch"},
  "alpha": {"source": "mask", "feather_px": 3, "erode_px": 3, "outside_zero": true}
}
```

**流程**：

```
输入：base_image, mask(0-255), prompt, options
1. 规范化：EXIF 转正、sRGB、最大边限制（8GB 4096 / 4GB 2048；蒙版编辑默认 2048）。
2. 蒙版校验：尺寸一致、二值/软蒙版、至少一个白像素、底图不透明；二值阈值 >127。
3. 计算 bbox，外扩 padding（默认 32px 或 10%），裁剪 base_crop / mask_crop。
4. 选择 API 策略：
   A. 网关支持 mask：发送全图 + mask + prompt；
   B. 不支持 mask：发送 base_crop + prompt；
   C. 支持多图：base_crop + 标注图（可选）+ prompt。
5. 取回结果：
   - **策略 A 且返回全图**：先按原 bbox 裁回 crop 区域，再进入尺寸校验；
   - 尺寸不符：优先等比缩放；比例差异 >5% 则 crop/pad 到 crop 尺寸，记录 normalized 策略；
   - 多图返回：取第一张或用 provider 指定；记录索引。
6. 色彩匹配：Lab 均值/方差对齐 base_crop（可开关；只对 alpha>0 区域统计）。
7. 合成：最终 alpha = 原 mask 先 erode feather_px 再高斯羽化；**只允许 alpha>0 区域变化**；`seamlessClone` 仅对 alpha>0 生效；最后把 alpha=0 区域用原图像素回填。编辑请求的 `image_size` 忽略，输出尺寸默认等于底图。
8. 偏离检测：SSIM/感知哈希低于阈值 → 标记 `low_confidence`，前端提示重试；不自动接受。
9. 输出：edited.png、composite.png、mask_debug.png、diff.png、transform.json。
```

**软蒙版/对象级**：

- 标注画布：画笔、矩形、椭圆、箭头、文字标签。
- 对象点选：SAM 2 生成对象掩码；用户确认/加选/减选。
- 发送策略：优先“干净裁剪 + 提示词”，不把标注墨迹送进 API；若网关支持多图，可附标注图作为参考。
- 软蒙版：v1 本地实现为 `alpha`（0–255），不依赖官方 annotation；官方 annotation 仅作未来扩展。
- 失败兜底：保留原图，输出错误/重试；不把失败结果写入历史。

**蒙版外 diff=0 验收**：

- 最终 alpha=0 的区域，`composite` 与 `base_image` 逐像素逐通道绝对差 = 0（无损 PNG、sRGB、uint8）。
- 测试 fixture 覆盖：矩形/圆形/羽化/软蒙版/贴边/全透明/全不透明；输出 `diff.png`（全黑=通过）。

### 6.3 透明背景 / 抠图（F01/F19）

**文生透明**：

1. API 生图：提示词要求 “isolated subject, plain neutral background, no shadow”；若网关支持透明输出则直接用。
2. 本地 BiRefNet（general/matting）生成 alpha。
3. alpha 后处理：去白边/溢色、羽化、腐蚀/膨胀、去孤立小岛、裁剪透明边。
4. 输出 PNG（RGBA）；可选背景色替换/棋盘格预览。

**上传抠图**：

1. 本地 BiRefNet；可选 API 编辑清理（去杂物、补边缘）。
2. 若需要“二次抠图”：见下。

**二次抠图（F01 明确流程）**：

```
输入：原图 或 初次抠图结果
1. 第一段（可选，API）：
   - 输入原图/初次 composite；prompt 要求清理边缘/去背景杂物/补全主体；
   - 若网关失败：跳过，直接第二段。
2. 第二段（本地）：
   - BiRefNet 对第一段结果重新抠图；
   - alpha 精修（去白边/羽化/腐蚀/去岛）；
   - 若第一段保留了原 alpha，则与第二段 alpha 取交/加权（可配）。
3. 输出：alpha_v2.png、transparent_v2.png、compare.png。
4. 失败回退：第一段失败 → 本地二次抠图；第二段失败 → 返回初次结果并标记 `degraded`。
```

**透明 PNG 编辑（F19）**：

1. 传入 RGBA；API 编辑时若保留 alpha 则直接用；否则本地重新抠图。
2. 支持“保留透明”或“放到新背景（opaque）”。
3. 验收：alpha 通道存在；透明区域不被白底填充；导出 PNG 重新打开 alpha 保留。

### 6.4 对象分割（F16）

```
输入：image, targets[]（文本描述）, placement(canvas|center)
1. GroundingDINO / Florence-2 按 targets 检测框。
2. SAM 2 以框/点生成掩码；多目标逐个。
3. BiRefNet 对每个目标做 alpha matte（发丝/玻璃用 matting）。
4. 按 placement：
   - canvas：保持原画布位置/尺寸，输出全画布 RGBA；
   - center：裁剪到主体，居中，留透明边距。
5. 输出：object_0.png... + masks.json（bbox、score、label）。
```

- 拥挤场景可附“标注图”辅助（红框/圈/箭头），但本地优先用 SAM 2 掩码。
- `options.high_quality=true`：SAM 2 `points_per_side=32`、输入上限提高一档（4GB 仍 ≤768，8GB 1024）；`false`：16。仅影响本地分割，不涉及官方 thinking。
- 4GB：SAM 2 tiny + BiRefNet-lite + Florence-2-base；输入 ≤768（1024 标 experimental，需 tiling + 实测）。

### 6.5 图层拆解 — 照片管线（F02）

```
输入：image, mode=photo, objects[]（可选）, max_layers
1. 预处理：EXIF、sRGB、最大边 2048（8GB）/1536（4GB）；4GB matte 输入 ≤768（1024 需 tiling + 实测）。
2. 深度：Depth Pro 2（8GB，待实测）或 DA-V2-S（4GB）；归一化；可选深度聚类成背景/中景/前景。
3. 分割：
   a. SAM 2 自动掩码（points_per_side=16/32）；
   b. GroundingDINO/Florence-2 按用户对象/自动 caption 检测；
   c. 合并去重（IoU NMS），保留 top-K。
4. 用户勾选层（自动模式选显著对象 + 深度层）。
5. 抠图：BiRefNet 对每层出 alpha；全画布对齐；4GB 用 tiling/512–768。
6. 补全：按深度从远到近，逐层从背景移除；LaMa 补全；失败用 OpenCV。
7. 文字层：PaddleOCR 检测/识别；文本框作为文字层；LaMa 去除底图文字；保存文字元数据。
8. 输出：background.png（不透明）、layer_*.png（RGBA）、layers.json、composite.png、ZIP。
```

**质量门禁**：

- 每层：alpha 覆盖率（1%–95%）、孔洞率、bbox 合理；不达标标记 `low_quality`。
- 背景：补全覆盖率 ≥95%；接缝 diff 低于阈值。
- 遮挡/阴影/反射：按深度排序；阴影可并入主体层或单独层；必要时提示用户手动加选。
- 失败回退：减少层数（仅背景+前景）→ 仅前景抠图 → 返回 `degraded` 并说明。
- 4GB：默认最多 3 层（背景+2 前景）；8GB 最多 6–8 层（可配）。

### 6.6 图层拆解 — 动漫管线（F02）

```
输入：image, mode=anime
1. 检查 VRAM ≥ 8GB；否则返回 vram_insufficient（提示需 8GB）。
2. See-through：
   - 默认 768，NF4 量化；1024 为可选项；
   - NF4 需 Turing+；Windows 原生 bitsandbytes 先验证；
   - 失败回退 block-swap（bf16）或 group_offload；
   - 仍 OOM：降分辨率 512/640，或返回明确错误。
3. 输出 PSD；用 psd-tools 解析图层名/顺序/可见性。
4. 导入图层栈；可选 BiRefNet 边缘精修；可选 PaddleOCR 文字层。
5. 输出：layer_*.png、layers.json、composite.png、ZIP/PSD。
```

- 8GB 下建议关闭其它任务；GPU 锁保证独占。
- 12–16GB 为全精度舒适区；README 标注。
- 4GB 不提供动漫分层；UI 显示“需 8GB”。

### 6.7 分层 SVG（F03）

**T2SVG**：API 生图 → 本地分层/OCR → SVG 组装。
**I2SVG**：上传图 → 本地分层/OCR → SVG 组装。

**按档位分支**：

| 档位 | 分层 | 非文字层 | 文字层 | 回退 |
|---|---|---|---|---|
| 4GB | SAM 2 + OCR 轻量；最多 4 层 | vtracer 或 base64 PNG | PaddleOCR + `<text>` | 全位图 + 文字层 |
| 8GB | 照片/动漫管线 | 百度 Unlimited-SVG 逐层；失败回退 vtracer/位图 | PaddleOCR + `<text>`；可选 Unlimited-SVG | 位图 + 文字层 |
| 12GB+ | 同上 | Unlimited-SVG BF16 更稳 | 同上 | 同上 |

**流程**：

```
1. 分层：照片 6.5 / 动漫 6.6 / 轻量 SAM 2 + OCR。
2. 文字层：
   - PaddleOCR 检测/识别；行级 bbox、文字、置信度、颜色采样；
   - 估计字号（bbox 高度）、对齐、旋转（0/90/180/270，暂不做透视校正）；
   - 生成 TextLayer：{id, text, bbox, font_family, font_size, fill, align, rotation, confidence}；
   - **高置信度（≥0.6）**：生成可编辑 `<text>`；
   - **低置信度（<0.6）**：保留为位图文字层（`raster_text=true`），或标记“需人工确认”后由用户决定是否转 `<text>`；
   - 从底图移除文字（LaMa）。
3. 非文字层：
   - 8GB+：百度 Unlimited-SVG（<image> SVG:）逐层生成；每层限时（默认 120s）与 token 上限；
   - 解析 SVG，白名单清洗，提取内容，包进 <g id="layer-...">；
   - 失败/超时/照片类：嵌入 base64 PNG <image>，标 `raster_layer=true`；
   - 简单图形：vtracer 兜底。
4. 组装：<svg viewBox="0 0 W H"> + <defs>（可选字体）+ 按顺序的 <g>；
   - 每层保持原画布坐标：Unlimited-SVG 输出若为独立画布，按其 bbox 平移/缩放回原坐标；
   - 文字层用原 bbox 定位。
5. 预览：用分层合成 PNG 作为 preview.png（不依赖 SVG 渲染）。
6. 清洗：见 §10.4；限制 20MB。
7. 前端编辑器：解析 SVG → 图层列表 + 文本列表；
   - 改文字内容/字体/字号/颜色/位置；
   - 显隐图层；撤销/重做/缩放；
   - 导出 SVG/PNG。
8. 字体：系统字体 + 用户上传 TTF/OTF；可选 base64 嵌入 @font-face（单字体 ≤2MB，仅 woff2/ttf/otf，`data:font/...`）；字体匹配标注“近似”。CSP 需允许 `font-src data:`（见 §10.4）。
```

**失败回退**：Unlimited-SVG 不可用 → vtracer → base64 PNG；**已接受的高置信度文字层**保留 `<text>`（可编辑），低置信度文字保留为位图文字层（`raster_text=true`）。照片类输入优先位图，避免 Unlimited-SVG 长尾/慢。

### 6.8 稠密视觉感知（F17）

```
输入：image, tasks[depth, instances, normals]
深度：
  - 8GB：Depth Pro 2（待实测）；4GB：DA-V2-S；
  - 输出 colorized.png + depth_16bit.png（可选 npy）。
实例分割：
  - SAM 2 自动掩码；颜色化；JSON（bbox/area/score）。
法线：
  - 8GB：DSINE（非商用）；4GB：由相对深度 Sobel 推导；
  - 4GB 输出标注“近似法线（由相对深度推导）”，不承诺 metric/camera-space 精度；
  - 8GB DSINE 输出 normal_rgb.png。
输出：perception.json + 各 PNG；前端图层开关/导出。
```

- DSINE 需下载前许可确认；4GB 禁用 DSINE。
- Depth Pro 2 若 8GB 峰值超限，自动回退 DA-V2-S 并标记 `degraded`。

### 6.9 虚拟试穿（F20）

**API 模式**（默认）：

1. 人像/服装上传；本地 BiRefNet 抠服装、SAM 2 分割人像（可选）。
2. 参考图预处理：服装居中/去背景；人像保持比例。
3. 调 API：参考图 + 提示词（“让图 1 的人穿上图 2 的衣服，保持姿态/光线”）。
4. **输出语义**：API 返回整张试穿图；本地只做边缘/色彩微调，不重新合成背景。
5. 若网关只返回 overlay：按网关返回的坐标/蒙版合成；未提供则失败并提示。
6. 人物安全护栏：设置项透传（若网关支持）；UI 提示遵守人物肖像/隐私规范。

**CatVTON 模式**：

1. 检查 8GB；加载 CatVTON（899M）。
2. 人像 + 服装 → 试穿结果；512–768（4GB 不提供）。
3. 本地 alpha/边缘清理；输出。
4. 下载前展示 CC BY-NC-SA 许可并确认。

### 6.10 故事板 / 图文混排（F21，完整版）

```
输入：主题/简报, 参考图/PDF, 场景数（默认 6，最大 12）
1. 本地 Qwen3-4B-Instruct（8GB）生成 JSON：
   {title, style, scenes:[{text, image_prompt, aspect_ratio, continuity_note}]}
   JSON 走五级容错解析；字段校验/裁剪。
2. 用户可编辑场景文字/提示词/顺序；可锁定角色/风格描述。
3. 逐场景调 API 生图；每张带 continuity_note/参考图（若网关支持）。
4. 前端图文混排渲染；单场景可改文字/提示词/重生成。
5. 导出：
   - HTML（自包含，图片 base64 或相对路径）；
   - Markdown；
   - PDF（PyMuPDF 排版：标题/正文/图片/页边距；图片过大自动缩放）。
6. 成本/耗时提示：显示“将调用 N 次 API”；不虚构金额。
4GB：模板模式（用户填场景表），不跑 LLM。
```

**验收场景**：≥6 场景；角色/风格描述在场景间一致；单场景重生成不影响其他；导出 PDF 可打开且图文不重叠；LLM JSON 非法时降级为模板。

### 6.11 PDF 输入（F22，完整版）

```
1. 上传 PDF（≤50MB、≤50 页）；检测加密：加密 PDF 拒绝并提示。
2. PyMuPDF 渲染页面 PNG（150 DPI，像素上限）；提取文本；扫描页无文本时可选 PaddleOCR。
3. 页面缩略图；用户选页/范围；支持旋转/裁剪。
4. 选页可作为：生成参考图、编辑底图、故事板素材。
5. 输出：页面图、文本、引用元数据；可导出结果包（ZIP）与结果 PDF。
```

**验收场景**：加密 PDF 拒绝；扫描件 OCR；页码范围；旋转/裁剪；结果 PDF 导出；页数/像素上限。

### 6.12 进度日志（F18）

- SSE 事件：`stage`、`progress`、`log`、`artifact`、`done`、`error`。
- 阶段示例：`预处理 → 深度 → 分割 → 抠图 → 补全 → OCR → 组装 → 完成`。
- 不做 thought images、不做 VLM 思考摘要。
- 前端阶段条 + 事件日志；支持取消。

### 6.13 多轮会话（F07）

- **Session API**：`POST /api/v1/sessions` 创建；`POST /api/v1/sessions/{id}/turns`（`SessionTurnRequest`）追加；`GET /api/v1/sessions/{id}` 查询；`POST /api/v1/sessions/{id}/undo` 回退最后一轮；`DELETE /api/v1/sessions/{id}` 删除；`GET /api/v1/sessions` 列表。
- **上下文策略**：下一轮 base = 上一轮 `composite.png`（不是原始图），保证累积编辑；可选“从原图重新开始”。
- **持久化**：SQLite `sessions`/`turns`；每轮保存 prompt、mask、transform、provider request id、artifacts。
- **历史**：前端线程视图；可对比任意两轮；分支（复制 session）v1 可选。
- **失败**：失败轮不写入 history；保留输入供重试。
- **透明 PNG**：若 base 有 alpha，保留；合成时 alpha 外回填。
- **验收**：连续 3 轮编辑；第 3 轮蒙版外像素等于第 2 轮；刷新后会话可恢复；撤销可用。

### 6.14 多参考图（F08）

- **角色/顺序**：每张参考图带 `role`（product/model/style/prop/other）与 `order`；prompt 模板写明“image 1 = ...”。
- **上限**：由 `provider_caps.max_reference_images` 决定；未探测默认 1；超过则提示/裁剪。
- **预处理**：本地抠图/裁剪/压缩；统一 sRGB；去除 EXIF。
- **降级**：
  - 网关只支持 1 张：选主参考图 + prompt 描述其他；或本地拼成 contact sheet（标注序号）作为单图。
  - 网关不支持参考图：仅 prompt 生成，明确标记 `degraded`。
- **验收**：2/4 张参考图；角色/顺序可调；超过上限有提示；失败可重试。

### 6.15 尺寸 / 比例（F09）

- **允许范围**：仅原生 1K/2K；**禁止 4K/8K/upScale**（F06 不做）。即使 `provider_caps.sizes` 声明 4K/8K，v1 也不开放；契约测试断言请求中不出现 `upscale`/8K/4K 放大参数。
- **比例**：优先 provider 声明；未声明用 1:1、3:2、2:3、16:9、9:16；自定义 W×H 仅在 provider 支持且尺寸在 1K/2K 范围内时开放。
- **本地归一化**：输出尺寸与请求不符时，等比缩放 + 居中 pad/crop；记录 `normalized`。
- **编辑**：蒙版编辑默认保持底图尺寸；不强制比例；`image_size` 在编辑请求中忽略。
- **验收**：1K/2K；比例切换；provider 不支持时禁用；输出尺寸与记录一致；无 upscale/8K 请求。

### 6.16 文字 / HEX 颜色 / 字体 / 本地化（F10）

> API 入口：`POST /api/v1/edit`，`action=translate|recolor|restyle_text`，参数走 `text_options`（source_lang/target_lang/hex/font_family/font_file_id）。

```
输入：image, action(translate|recolor|restyle_text), text_options
1. 文字识别：PaddleOCR 检测/识别；bbox/文本/置信度。
2. 本地化：
   - 用户选目标语言；生成翻译 prompt（保留版式/字体风格）；
   - API 编辑（整图或文字区域裁剪 + 本地合成）；
   - 本地回填：文字区域蒙版；校验文字是否溢出 bbox。
3. HEX 上色：
   - UI 取色器/输入 HEX；本地采样目标区域颜色；
   - prompt 写入 HEX；API 编辑；本地合成/校验颜色偏差（ΔE）。
4. 字体：
   - 字体名输入 + 本机字体列表；上传 TTF/OTF/WOFF2（≤2MB）→ `POST /api/v1/fonts` 返回 `font_file_id`；
   - 上传校验 magic/格式/大小/许可声明；字体文件只读、不执行；SVG 内嵌仅 `data:font/...`；
   - API prompt 指定字体名；本地 SVG/文字层用实际字体；
   - 字体匹配为近似；UI 标注。
5. 验收：翻译后版式不崩；HEX 偏差可测；字体可替换；失败回退原图。
```

- 文字区域蒙版来自 OCR bbox（可扩张）；合成走 §6.2。
- 低置信度 OCR 提示人工确认；不自动覆盖原图。

### 6.17 透明 PNG 编辑（F19）

- 输入 RGBA；API 编辑；若网关不支持 alpha，本地重新抠图（§6.3）。
- 保留透明或放新背景；导出 PNG 校验 alpha。
- 验收：alpha 存在、透明区域不被填充、重新打开一致。

---

## 7. API 契约

### 7.1 通用约定

| 项 | 约定 |
|---|---|
| Base URL | `http://127.0.0.1:8266`（默认） |
| 认证 | 启动握手 → session HttpOnly Cookie；除 `/api/health`、`/api/v1/auth/start`、静态资源外，所有 `/api/v1/*` 需要认证 |
| Content-Type | JSON `application/json`；上传 `multipart/form-data`；响应 `application/json` 或文件流 |
| 幂等 | `POST` 创建任务支持 `Idempotency-Key` 头；同 Key 60s 内返回同一 task |
| 超时 | 客户端默认 30s；长任务返回 202 + task_id；SSE 心跳 15s |
| 分页 | `?limit=&cursor=`；默认 20，最大 100 |
| 状态码 | 200/201/202/204/400/401/403/404/409/413/415/422/429/500/503 |
| 时间 | ISO-8601 UTC |
| 版本 | `/api/health` 返回 `version`（单点真源 `app/__init__.py`） |

### 7.2 认证、CSRF、Origin/Host、CORS

- **启动握手**：`GET /` 返回页面时创建 `startup_tokens` 记录并设置一次性 `startup_token` HttpOnly/SameSite=Strict Cookie（TTL 5 分钟，`used_at` 服务端标记，重放失败）。前端随后调用 `POST /api/v1/auth/start`（**免认证、免 CSRF**，仅此端点与 `/api/health`、静态资源例外）；服务端读取该 Cookie、不要求 body，原子标记 `used_at` 后设置 `session` HttpOnly Cookie（TTL 12 小时）与 `csrf` 可读 Cookie，返回 `{ok, csrf_token}`，并在 `auth_sessions` 写入 `session_token_hash/csrf_token_hash/expires_at`。startup Cookie 缺失/过期/已用返回 401 `reopen_page`；失败限速 5 次/分钟/IP。
- **登出/撤销**：`POST /api/v1/auth/logout` 清除 Cookie 并在 `auth_sessions` 写 `revoked_at`；认证中间件只接受未撤销、未过期、hash 匹配的 session；登出后旧 Cookie 立即失效。会话轮换。
- **认证范围**：除 `/api/health`、`POST /api/v1/auth/start`、静态资源外，所有 `/api/v1/*` 需要有效 session；未认证 401。
- 所有状态变更请求校验 `Origin`/`Host` 允许列表（默认仅 `http://127.0.0.1:8266`；如确需 `localhost`，必须显式加入并保持页面与 API 同 host）。前端统一使用同源相对路径（`/api/...`），避免 Cookie host-only 导致丢失。
- CSRF：双提交 Cookie + `X-CSRF-Token` 头；缺失/不匹配 403。`/auth/start` 显式豁免。
- CORS 默认关闭；需要跨源时显式配置 `cors_origins`，并仍要求认证。
- 设置/Key 修改、删除任务、模型下载、许可 override 等敏感操作要求二次确认（`confirm=true` + CSRF）。
- 局域网开放（`host: 0.0.0.0`）需显式配置 `api_token`；README 给出风险提示。
- 文件下载：`Content-Disposition: attachment`、`X-Content-Type-Options: nosniff`；SVG 预览走沙箱 iframe。

### 7.3 端点与 Schema

> 所有任务型端点返回 `202 {task_id}`；查询/SSE/取消见 §7.4/7.5。以下为关键字段，完整 schema 由 pydantic 生成 OpenAPI。

| 方法 | 路径 | 请求 | 响应 |
|---|---|---|---|
| GET | `/api/health` | — | `{status, version, provider_ready, models_ready, gpu}` |
| POST | `/api/v1/auth/start` | —（读 startup Cookie，免认证/CSRF） | `{ok, csrf_token}` + session/csrf Cookie |
| POST | `/api/v1/auth/logout` | — | `{ok}` |
| GET | `/api/v1/config` | — | 脱敏配置 |
| GET/POST | `/api/v1/settings` | `SettingsPatch` | 脱敏配置；保存热更新 |
| GET | `/api/v1/keys` | — | `{keys:[{id,masked,state,cooldown_until,uses}]}` |
| POST | `/api/v1/keys/reset` | `{confirm:true}` | `{ok}` |
| GET | `/api/v1/provider/caps` | — | `{capabilities, probed_at, verified}` |
| POST | `/api/v1/provider/probe` | `{confirm:true}` | `{task_id}`（真实调用，提示可能产生费用） |
| GET | `/api/v1/models` | — | `{models:[ModelInfo]}` |
| POST | `/api/v1/models/{id}/download` | `{accept_license:bool}` | `{task_id}` |
| POST | `/api/v1/fonts` | multipart `file`（ttf/otf/woff2 ≤2MB） | `{font_file_id, family, sha256}` |
| GET | `/api/v1/fonts` | — | `{fonts:[{font_file_id,family,size,created_at}]}` |
| DELETE | `/api/v1/fonts/{id}` | — | `{ok}` |
| POST | `/api/v1/generate` | `GenerateRequest` | `{task_id}` |
| POST | `/api/v1/edit` | `EditRequest` | `{task_id}` |
| POST | `/api/v1/transparent` | `TransparentRequest` | `{task_id}` |
| POST | `/api/v1/layers` | `LayersRequest` | `{task_id}` |
| POST | `/api/v1/svg` | `SvgRequest` | `{task_id}` |
| POST | `/api/v1/segment` | `SegmentRequest` | `{task_id}` |
| POST | `/api/v1/perceive` | `PerceiveRequest` | `{task_id}` |
| POST | `/api/v1/tryon` | `TryonRequest` | `{task_id}` |
| POST | `/api/v1/storyboard` | `StoryboardRequest` | `{task_id}` |
| POST | `/api/v1/pdf` | multipart file | `{pdf_id, pages}` |
| GET | `/api/v1/pdf/{id}/pages` | `?range=` | `{pages:[...]}` |
| POST | `/api/v1/pdf/{id}/pages` | `{selected:[int], range, rotate:{index:deg}, crop:{index:[x,y,w,h]}}` | `{pages:[...]}`（持久化选中/变换） |
| GET | `/api/v1/sessions` | `?limit=&cursor=` | `{sessions:[...]}` |
| POST | `/api/v1/sessions` | `{title}` | `{session_id}` |
| POST | `/api/v1/sessions/{id}/turns` | `SessionTurnRequest` | `{task_id, turn_id}` |
| GET | `/api/v1/sessions/{id}` | — | `{session, turns:[...]}` |
| POST | `/api/v1/sessions/{id}/undo` | — | `{ok}` |
| DELETE | `/api/v1/sessions/{id}` | — | `{ok}`（删除会话与 turns，产物按 TTL） |
| GET | `/api/v1/tasks/{id}` | — | `Task` |
| GET | `/api/v1/tasks/{id}/events` | `Last-Event-ID?` | SSE |
| POST | `/api/v1/tasks/{id}/cancel` | — | `{ok}` |
| GET | `/api/v1/files/{task_id}/{name}` | — | 文件流 |

**GenerateRequest**：

```json
{
  "prompt": "string, 1..4000",
  "references": [{"data_base64": "...", "mime": "image/png", "role": "product|model|style|prop|other"}],
  "size": "1024x1024",
  "aspect_ratio": "1:1",
  "n": 1,
  "options": {"provider_model": null, "negative_prompt": null}
}
```

> `n` 在 v1 固定为 1；请求 `n>1` 返回 422（批量 F12 不在范围）。

**EditRequest**：

```json
{
  "image_base64": "...",
  "mask_base64": "...",
  "prompt": "string",
  "mode": "hard|soft",
  "action": "edit|translate|recolor|restyle_text",
  "text_options": {
    "source_lang": "auto",
    "target_lang": "zh-CN",
    "hex": "#1B4F9C",
    "font_family": "Inter",
    "font_file_id": null
  },
  "options": {
    "crop_padding": 32,
    "feather_px": 3,
    "erode_px": 3,
    "color_match": true,
    "seamless": true,
    "provider_style": "auto",
    "image_size": null,
    "return_debug": true
  }
}
```

> `image_size` 仅生成类请求使用；编辑请求忽略/置空，输出尺寸默认等于底图。`action` 为 `translate/recolor/restyle_text` 时走 §6.16 文字管线；`text_options` 按 action 取用。

**SessionTurnRequest**：

```json
{
  "prompt": "string",
  "mask_base64": "...",
  "mode": "hard|soft",
  "action": "edit|translate|recolor|restyle_text",
  "text_options": {},
  "options": {"crop_padding": 32, "feather_px": 3, "erode_px": 3, "color_match": true, "seamless": true, "return_debug": true}
}
```

> base 图由 session 上一轮 `composite` 决定；`image_base64` 不在 turns 请求中，避免上下文分叉。`options` 与 `EditRequest` 的合成选项对齐；缺省用服务端默认值。

**TransparentRequest**：

```json
{
  "mode": "generate|cutout|second_pass|edit_alpha",
  "image_base64": null,
  "prompt": "isolated product on neutral background",
  "options": {"background": "transparent", "trim": true, "despill": true}
}
```

**LayersRequest**：

```json
{
  "image_base64": "...",
  "mode": "photo|anime",
  "objects": ["espresso machine", "ceramic mug"],
  "max_layers": 6,
  "options": {"auto_select": true, "text_layers": true, "export": ["png", "zip"]}
}
```

**SvgRequest**：

```json
{
  "mode": "t2svg|i2svg",
  "image_base64": null,
  "prompt": "layered event poster...",
  "layers_mode": "photo|anime|light",
  "options": {"use_unlimited_svg": true, "max_svg_mb": 20, "timeout_sec": 120}
}
```

**SegmentRequest**：

```json
{
  "image_base64": "...",
  "targets": ["the red espresso machine"],
  "placement": "canvas|center",
  "options": {"high_quality": true}
}
```

> 官方 `thinking_level` 不实现（v1 本地分割，不经网关）；UI 不展示。

**PerceiveRequest**：

```json
{
  "image_base64": "...",
  "tasks": ["depth", "instances", "normals"],
  "options": {"depth_model": "auto", "normals_model": "auto"}
}
```

**TryonRequest**：

```json
{
  "person_base64": "...",
  "garment_base64": "...",
  "mode": "api|catvton",
  "options": {"prompt": "keep pose and lighting", "resolution": "768"}
}
```

**StoryboardRequest**：

```json
{
  "brief": "string",
  "references": [{"data_base64":"...", "role":"style"}],
  "scene_count": 6,
  "options": {"use_llm": true, "export": ["html","pdf"]}
}
```

### 7.4 任务状态机、TTL、取消、重启

```
queued → running → done
              ├→ failed
              └→ cancelled
```

- `queued`：等待 GPU/API/队列；`position` 字段。
- `running`：`stage`、`progress` 0–1、`message`。
- 终态：`done/failed/cancelled`；`finished_at`。
- **TTL**：完成任务 24h 清理产物；失败/取消 1h；数据库 7 天；可配。
- **取消**：设置 `cancel_requested`；检查点响应；已产生部分产物保留并标记 `partial`；GPU 模型卸载。
- **重启**：启动时把 `running/queued` 标 `failed`（`reason=server_restart`）；不自动重跑；产物保留至 TTL。
- **幂等**：`Idempotency-Key` 60s 内返回同一 task；重复取消 200。

### 7.5 SSE 协议

```
event: stage
id: 12
data: {"task_id":"tsk_...","stage":"segment","progress":0.35,"message":"SAM 2 分割中","ts":"..."}

event: log
id: 13
data: {"level":"info","message":"..."}

event: artifact
id: 14
data: {"name":"layer_0.png","kind":"image","url":"/api/v1/files/..."}

event: done
id: 15
data: {"task_id":"tsk_...","status":"done","elapsed_ms":12345}

event: error
id: 16
data: {"code":"vram_insufficient","message":"..."}
```

- `id` 为递增 seq；支持 `Last-Event-ID` 重放最近 100 条；心跳 `: ping` 每 15s；终态后关闭。
- 前端断线降级轮询 `/api/v1/tasks/{id}`；重连带 `Last-Event-ID`。

### 7.6 错误表

| code | HTTP | 可重试 | 说明 |
|---|---|---|---|
| `unauthorized` | 401 | 否 | 未认证/令牌失效 |
| `reopen_page` | 401 | 是 | startup Cookie 缺失/过期/已用；需重新打开页面 |
| `forbidden` | 403 | 否 | Origin/CSRF/权限 |
| `not_found` | 404 | 否 | 任务/文件不存在 |
| `invalid_request` | 400 | 否 | 参数校验失败 |
| `payload_too_large` | 413 | 否 | 请求体/上传超过限制 |
| `unsupported_media_type` | 415 | 否 | Content-Type/文件类型不支持 |
| `invalid_mask` | 422 | 否 | 尺寸/格式/全黑 |
| `invalid_image` | 422 | 否 | 解码/像素超限 |
| `unsupported_size` | 422 | 否 | 网关不支持 |
| `provider_unavailable` | 503 | 是 | 端点不可达 |
| `all_keys_cooldown` | 503 | 是 | 全部 Key 冷却；带 `retry_after` |
| `rate_limited` | 429 | 是 | 网关限流 |
| `vram_insufficient` | 503 | 是 | 显存不足；带建议 |
| `model_not_downloaded` | 409 | 是 | 需下载模型 |
| `model_license_required` | 409 | 否 | 需接受许可 |
| `svg_invalid` | 422 | 否 | 解析/清洗失败 |
| `svg_too_large` | 413 | 否 | 超过大小 |
| `pdf_invalid` | 422 | 否 | 加密/损坏/超限 |
| `task_cancelled` | 409 | 否 | 已取消 |
| `internal_error` | 500 | 是 | 未预期错误 |

### 7.7 契约测试

- 每个端点：成功/参数缺失/类型错误/未认证/CSRF 失败/Origin 失败。
- 任务：202→SSE→done；取消；TTL；重启标记失败；幂等。
- SSE：事件顺序、id 递增、Last-Event-ID 重放、心跳、终态关闭。
- 错误表：code/HTTP/retryable 一致。
- OpenAPI schema 快照测试（防止契约漂移）。

---

## 8. 数据模型与存储

### 8.1 SQLite 表

```sql
-- tasks
CREATE TABLE tasks (
  id TEXT PRIMARY KEY, type TEXT NOT NULL, status TEXT NOT NULL,
  stage TEXT, progress REAL DEFAULT 0, params_json TEXT NOT NULL,
  error_json TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
  finished_at TEXT, idempotency_key TEXT
);
-- task_events（追加）
CREATE TABLE task_events (
  id INTEGER PRIMARY KEY AUTOINCREMENT, task_id TEXT NOT NULL,
  seq INTEGER NOT NULL, event TEXT NOT NULL, data_json TEXT NOT NULL,
  created_at TEXT NOT NULL
);
-- artifacts
CREATE TABLE artifacts (
  id TEXT PRIMARY KEY, task_id TEXT NOT NULL, name TEXT NOT NULL,
  kind TEXT NOT NULL, path TEXT NOT NULL, mime TEXT, width INTEGER, height INTEGER,
  meta_json TEXT, created_at TEXT NOT NULL
);
-- sessions / turns
CREATE TABLE sessions (id TEXT PRIMARY KEY, title TEXT, created_at TEXT, updated_at TEXT);
CREATE TABLE turns (
  id TEXT PRIMARY KEY, session_id TEXT NOT NULL, idx INTEGER NOT NULL,
  prompt TEXT, base_artifact_id TEXT, output_artifact_id TEXT,
  mask_artifact_id TEXT, transform_json TEXT, provider_request_id TEXT,
  created_at TEXT NOT NULL
);
-- models（commercial_use: true/false/conditional）
CREATE TABLE models (
  id TEXT PRIMARY KEY, task TEXT, tier TEXT, license TEXT,
  commercial_use TEXT NOT NULL DEFAULT 'false',
  license_url TEXT, requires_acceptance INTEGER DEFAULT 0,
  status TEXT, unverified_reason TEXT,
  local_path TEXT, source TEXT, sha256 TEXT, updated_at TEXT
);
-- pdf_docs
CREATE TABLE pdf_docs (
  id TEXT PRIMARY KEY, path TEXT, page_count INTEGER,
  pages_json TEXT, selected_json TEXT, created_at TEXT
);
-- storyboards
CREATE TABLE storyboards (
  id TEXT PRIMARY KEY, title TEXT, scenes_json TEXT, created_at TEXT, updated_at TEXT
);
-- settings（key/value + schema_version）
CREATE TABLE settings (
  key TEXT PRIMARY KEY, value_json TEXT, updated_at TEXT
);
-- auth_sessions / startup_tokens
CREATE TABLE startup_tokens (
  nonce TEXT PRIMARY KEY, created_at TEXT, expires_at TEXT, used_at TEXT
);
CREATE TABLE auth_sessions (
  id TEXT PRIMARY KEY, session_token_hash TEXT NOT NULL, csrf_token_hash TEXT NOT NULL,
  created_at TEXT, expires_at TEXT, revoked_at TEXT
);
```

- WAL 模式；事务写；事件分页查询。
- 迁移：`schema_version` 表 + 顺序迁移脚本。
- 清理：后台任务按 TTL 删除文件 + 记录；不删除用户主动保留的 session。

### 8.2 核心 JSON Schema

**Task**：

```json
{
  "id": "tsk_...", "type": "edit", "status": "running", "stage": "composite",
  "progress": 0.72, "params": {}, "outputs": [], "error": null,
  "created_at": "...", "updated_at": "...", "finished_at": null
}
```

**Artifact**：

```json
{"id":"art_...","name":"composite.png","kind":"image","url":"/api/v1/files/...","mime":"image/png","width":1024,"height":1024,"meta":{}}
```

**Layer**：

```json
{"id":"layer_0","name":"background","order":0,"image":"background.png","alpha":null,"bbox":[0,0,1024,1024],"depth":null,"text":null,"visible":true,"raster_layer":true}
```

**TextLayer**：

```json
{"id":"text_0","text":"PARIS JAZZ 2026","bbox":[100,80,600,160],"font_family":"Inter","font_size":48,"fill":"#1626C7","align":"left","rotation":0,"confidence":0.92,"raster_text":false}
```

**Transform**：见 §6.2。

### 8.3 存储布局

```
data/
  app.db
  tasks/<task_id>/
    manifest.json
    inputs/
    outputs/
  uploads/<uuid>/
  cache/
  provider_caps.json
  model_acceptance.json
models/                # gitignored
config.yaml            # gitignored
config.example.yaml
```

---

## 9. 前端设计

### 9.1 视觉系统

- 参考 `gpt-image-2.6-复刻` 的 Vercel/OpenAI 风格：浅色黑白灰 + 品牌绿/蓝；深色模式跟随系统 + 手动切换 + 防闪烁。
- 字体：系统无衬线 + 等宽；标题负字距；卡片阴影边框；圆角 6/8/12px。
- 图标：Lucide 内联 SVG；禁止 emoji、禁止自绘。
- 组件三态：hover/focus/disabled；focus ring；移动端触控 ≥ 44px。
- `DESIGN.md` 九节：主题/色彩/字体/组件/布局/深度/Do's & Don'ts/响应式/Agent 指南；关键 token 落 CSS 变量。

### 9.2 关键组件

| 组件 | 说明 |
|---|---|
| MaskEditor | 双 canvas 画笔/橡皮/撤销/清空/反选/扩张/收缩；蒙版预览 |
| AnnotationCanvas | 画笔、矩形、椭圆、箭头、文字标签；导出标注图/掩码 |
| LayerStack | 显隐、排序、透明度、单层下载、合成预览 |
| SvgEditor | 图层列表 + 文本列表；改内容/字体/字号/颜色；撤销/重做/缩放；导出 |
| CompareSlider | 前后图 clip-path 拉杆；触摸/键盘/双击回中 |
| StageBar | 阶段条 + 进度 + 取消 |
| EventLog | SSE 日志、错误、耗时；重连状态 |
| ModelStatus | 档位、模型下载/加载状态、VRAM、许可 |
| PdfPages | 页面缩略图、多选、文本预览、旋转/裁剪 |
| Storyboard | 图文混排、单场景重生成、导出 |
| Onboarding | 档位/端点/探针/模型下载四步 |

### 9.3 状态与数据流

- 原生 JS 模块；无构建；`fetch` + SSE；`localStorage` 保存主题/品牌色/最近参数/草稿。
- 任务状态以服务端为准；前端只缓存 UI 偏好。
- SSE 断线自动降级轮询；重连带 `Last-Event-ID`。
- 长任务可取消；取消需确认；未保存草稿离开提示。
- 全局错误 toast + 重试；空态说明；加载骨架。

### 9.4 可访问性与响应式

- 键盘可达：Tab/Enter/Esc/方向键；蒙版画布支持键盘微调；SVG 编辑器支持撤销/重做快捷键。
- ARIA：按钮/对话框/进度条/live region；对比度 ≥ 4.5:1；`prefers-reduced-motion` 降动效。
- 移动端：单列；画布优先；参数折叠；双指缩放/单指绘制切换；输入 16px 防 iOS 缩放。

---

## 10. 安全与合规

### 10.1 密钥与日志

- Key 只存 `config.yaml`/环境变量；`.gitignore` 首位；前端只看到掩码。
- 结构化日志白名单：`task_id/type/stage/status/elapsed/code`；禁止记录 `Authorization`、Key、prompt、图片路径、base64、provider 原始响应。
- 统一 `redact()`：错误响应只返回 `code/message`，不带路径/Key/堆栈。
- 交付前泄漏扫描：`sk-`、`Bearer `、`api_key`、`token=`、`cookie`、`BEGIN PRIVATE KEY` 等零命中；含 `n-agnes-key.txt` 检查。
- 项目根既有 `n-agnes-key.txt`：不读取、不打印、不提交；`.gitignore` 已排除。

### 10.2 上传与请求限制

- 图片 ≤ 20MB；PDF ≤ 50MB；字体 ≤ 2MB；请求体总大小 ≤ 60MB；base64 解码后同样校验。
- 像素上限：单图 ≤ 40MP；PDF 单页渲染 ≤ 16MP；总页数 ≤ 50。
- 字体：仅 ttf/otf/woff2；magic/格式校验；不执行；存 `data/fonts/`；仅作为 `data:font/...` 内嵌或本地引用。
- Pillow `MAX_IMAGE_PIXELS`；捕获 `DecompressionBombError`。
- PDF：禁用 JS/附件/嵌入文件；加密 PDF 拒绝并提示。
- 临时目录配额；上传并发限制；ZIP 导出限制（文件数/总大小）。
- 文件名清洗；拒绝路径穿越/保留名/ADS；路径 resolve 在任务目录内。

### 10.3 蒙版与合成

- 蒙版必须与底图同尺寸；PNG；至少一个白像素；二值/软蒙版校验；阈值 >127。
- 二值蒙版底图必须不透明；透明底图先警告/拒绝。
- 最终 alpha=0 区域逐像素等于原图（§6.2）；`diff.png` 全黑验收。
- 羽化只向内（先 erode 再 blur），保证原二值蒙版外 alpha=0。

### 10.4 SVG 解析与清洗

- 解析器：`defusedxml`/`lxml` 安全配置；禁止 DTD/实体/网络访问。
- 允许标签：`svg,g,defs,title,desc,text,tspan,image,path,rect,circle,ellipse,line,polyline,polygon,linearGradient,radialGradient,stop,clipPath,mask,style`（受限）。
- 禁止：`script,foreignObject,iframe,object,embed,audio,video,animate,set`；`on*` 事件；外部 `href`/`xlink:href`；`javascript:`；`data:text/html`；`@import`；`expression()`。
- `style`：解析后只保留安全属性（fill/stroke/font-*/text-anchor/opacity/transform/clip-path/mask）；`url()` 仅允许内部 `#id`。
- `@font-face`：**允许**，但仅 `src:url(data:font/woff2|ttf|otf;base64,...)`；单字体 ≤2MB；禁止外链字体；其余 `@import` 仍禁止。
- `image`：仅 `data:image/png|jpeg|webp`；嵌套 `data:image/svg+xml` 递归清洗；`<use>` 仅内部 `#id`。
- 大小限制 20MB；元素数/深度限制；解析失败 `svg_invalid`。
- 预览：sandbox iframe（无 `allow-scripts`）+ CSP `default-src 'none'; img-src data:; style-src 'unsafe-inline'; font-src data:`。
- 下载：`Content-Disposition: attachment` + `nosniff`。
- 测试 payload：`<script>`、`onload`、`javascript:`、外链 `<image>`、`<foreignObject>`、CSS `url()`、嵌套 SVG data URI、实体膨胀。

### 10.5 模型与许可

- 权重不入库、不打进发布包；首次使用下载；SHA256 校验；ModelScope→HF 降级。
- 注册表 `commercial_use`/`license_url`/`requires_acceptance`；下载前展示。
- 非商用/条件许可：LaMa（Places2 非商用）、Depth Pro 2（Apple 研究）、DSINE（Imperial 非商用）、CatVTON（CC BY-NC-SA）、See-through 权重（OpenRAIL++/RAIL-M，可商用但附使用限制，默认建议非商用）等；README/NOTICE 分层列明。
- 代码 AGPL-3.0-or-later；模型权重许可独立；默认非商用；商用需自行替换。
- API 输出的 SynthID/C2PA 等标识不得去除/遮挡；UI 可显示“AI 生成”提示。

### 10.6 隐私与人物

- 本地模型处理不上传；调用 API 时图片会发送到用户配置的端点，首次使用需提示。
- 不收集遥测；不记录图像内容。
- 人物/肖像：试穿与人物生成需遵守当地法律与平台条款；设置项透传 `person_generation`（若网关支持）；UI 提示。

### 10.7 部署授权红线

- 本项目不自动部署；不执行 `netlify deploy`/`vercel deploy`/触发自动部署的 `git push`。
- 仅当用户在本次对话明确指示时执行一次；否则只询问。

---

## 11. 里程碑与 Gate

| 里程碑 | 交付 | 验收 Gate |
|---|---|---|
| **M0 探针/选型/复用 gate** | 真实 Provider 探针；4GB/8GB 模型可行性实测；模型 manifest 初稿；**复用资产最小冒烟**（Agnes 蒙版/滑块、QianLoop Key 池、SSRF、JSON 容错、参考项目骨架） | 探针结果落盘；4GB/8GB 至少一组管线跑通；复用冒烟记录归档；不通过项标 experimental/禁用 |
| **M1 骨架** | FastAPI、配置、Key 池、任务/SSE、Auth/CSRF、静态壳、设置页、健康检查 | 服务启动；认证/CSRF/Origin 测试通过；设置热更新；Key 池状态可见 |
| **M2 模型管理** | 注册表、ModelScope/HF 下载、校验、VRAM 分档、懒加载、GPU 锁/队列 | 4GB/8GB 识别；下载断点/校验/许可确认；GPU 锁并发测试 |
| **M3 透明 + 对象分割 + F19** | F01 二次抠图、F16、F19、BiRefNet/SAM 2、合成 | 文生透明/上传抠图/多对象分割/alpha 保留可导出；蒙版 diff 测试 |
| **M4 精准编辑** | F04、F05、F07、蒙版/标注编辑器、区域编辑/合成 | 蒙版外 diff=0；多轮 3 轮可恢复；撤销可用 |
| **M5 图层拆解** | F02 照片管线 + See-through 动漫管线 + 图层栈 | 照片/动漫可出层/导出；4GB/8GB 档位正确；质量门禁 |
| **M6 SVG** | F03 T2SVG/I2SVG、Unlimited-SVG、OCR 文字层、SVG 编辑器/清洗 | SVG 可编辑文字/图层；XSS payload 全拦截；4GB 回退可用 |
| **M7 感知 + 日志** | F17 深度/实例/法线、F18 进度日志 | 三类输出可导出；SSE 阶段完整；4GB/8GB 降级正确 |
| **M8 扩展** | F08、F09、F10、F20、F21、F22 | 多参考/尺寸/文字颜色/试穿/故事板/PDF 验收场景通过 |
| **M9 交付** | 测试闭环、README/LICENSE/NOTICE、发布打包、回收入库 | 见下 |

**M9 Gate（强制）**：

1. 独立测试代理全面测试 → 修复 → 再测；两轮仍有问题暂停汇报。
2. 版本号单点真源（`app/__init__.py`）与所有出现处一致；CHANGELOG 更新。
3. 构建/静态产物断言：`static/index.html` 非空、引用的 `script/link/img` 全部 200、无 404、无临时调试文件。
4. 泄漏扫描=0（含既有密钥文件检查）；路径穿越/SVG XSS/上传炸弹/SSRF 测试通过。
5. 4GB/8GB 实机 gate 记录（模型峰值/耗时/降级行为）。
6. 复用资产最小冒烟记录 + 《复用优先走查记录》。
7. 按用户指示**不使用 Notion MCP**；Spec 审批与阶段汇报在对话中完成；用户明确批准。
8. 交付前用提问工具问：“此次更新是否存在问题或有建议？”直到用户确认。
9. 部署授权红线：未获本次对话明确指示不部署。

---

## 12. 测试计划

### 12.1 单元测试

- 配置加载/校验/热更新；Key 池轮询/冷却/失效；JSON 五级容错。
- 蒙版校验；区域编辑合成（最终 alpha=0 区域 diff=0）；色彩匹配/羽化/Transform。
- SVG 清洗（脚本/外链/事件/实体/CSS/嵌套 SVG/大小）；图层合并/排序；TextLayer。
- 模型注册表/下载校验/档位选择；ProviderAdapter 三种 edit_style；官方/网关能力映射。
- PDF 解析/页面渲染/加密拒绝；故事板 JSON 校验。
- 日志 redact；错误响应不含路径/Key；EXIF 剥离。
- 字体上传：ttf/otf/woff2 通过；伪造扩展名/超大/损坏文件拒绝；删除后引用失效。

### 12.2 集成测试

- Mock Provider：T2I/编辑/蒙版/多参考/错误码/URL 返回 SSRF。
- 本地模型冒烟：BiRefNet、SAM 2、LaMa、PaddleOCR、DA-V2-S（小图）。
- 任务/SSE/取消/TTL/重启/幂等；4GB/8GB 降级；GPU 锁/队列/OOM。
- **8GB 发布强制 gate**：See-through 768 NF4、Unlimited-SVG Q4+offload、CatVTON、Qwen3-4B 至少各跑通一条链路（需模型）；未通过不得发布 8GB 档。4GB 发布强制 gate 同样必跑；12GB 专项可选。
- 模型下载：断点/校验/源降级/许可确认/失败恢复。

### 12.3 E2E（Playwright）

- 生成台：文生图、多参考、试穿、故事板、PDF。
- 精准编辑：画蒙版、提交、对比、接受、下载；3 轮会话；撤销。
- 图层工坊：照片/动漫切换、图层显隐、导出。
- SVG 工坊：T2SVG/I2SVG、改文字/字体/颜色、导出。
- 透明素材：上传抠图、二次抠图、边缘精修、棋盘格、导出。
- 感知分析：深度/实例/法线开关、导出。
- 响应式：桌面 + 移动视口；主题切换；设置保存；onboarding。

### 12.4 安全/可靠性/性能

- **鉴权**：未认证/错误 Cookie/CSRF 缺失/Origin 不匹配 → 401/403；startup token 重放失败；登出后旧 session 立即失效；过期 session 拒绝。
- **Key 泄漏**：日志/错误/前端/导出文件中无 Key；扫描脚本。
- **路径穿越**：`../`、绝对路径、保留名、ADS、长路径、中文/空格路径。
- **SVG XSS**：payload 集全拦截；预览 iframe 无脚本执行。
- **上传炸弹**：超大 base64/像素/PDF 页数/解压炸弹 → 413/422。
- **SSRF**：用户 URL + provider 返回 URL 均拒绝私网/环回/元数据。
- **任务**：SSE 重连/Last-Event-ID；取消；重启；TTL；并发。
- **性能**：4GB 抠图/分割 P50；8GB See-through 768；模型加载；SSE 首事件；队列等待。
- **构建产物**：`static/index.html` 非空；资源 200；无 404；无调试文件。
- **版本一致性**：脚本核对所有出现处。

---

## 13. 风险与对策

| 风险 | 影响 | 对策 |
|---|---|---|
| 4GB 峰值超预算 | OOM/功能不可用 | 512/768 + tiling；tier gate；实机实测；禁用重模型 |
| 8GB See-through/Unlimited-SVG 峰值超限 | 管线不可用 | 768/Q4+offload；block-swap；vtracer 回退；标 experimental |
| Windows NF4/bitsandbytes 不可用 | 动漫管线失败 | M2 验证；block-swap/WSL2 文档；不承诺 NF4 |
| Unlimited-SVG 照片类慢/长尾 | 超时 | 逐层限时；照片优先位图；vtracer 回退 |
| 网关不支持 mask/多参考/尺寸 | 功能降级 | 探针 + 能力矩阵；crop+合成；禁用/提示 |
| 合成接缝/色差 | 结果不自然 | 色彩匹配、羽化、seamlessClone、偏离检测、重试 |
| SVG 安全 | XSS/外链 | 白名单解析 + CSP + 沙箱 + payload 测试 |
| 字体匹配不准 | 文字层失真 | 系统/上传字体；标注近似；手动改 |
| 模型许可非商用 | 分发/商用受限 | 分层 NOTICE；下载确认；默认非商用 |
| 模型下载体积/断点 | 磁盘/网络失败 | 预检/续传/校验/源降级/取消 |
| GPU 争用/队列 | 等待/OOM | 单 worker + 文件锁 + 队列 + 取消 + OOM 清理 |
| 中文路径/编码 | Windows 兼容 | UTF-8；pathlib；路径矩阵测试 |
| 既有密钥文件 | 泄漏 | 不读取；gitignore；扫描 |
| 任务重启丢失 | 体验 | SQLite 持久化；重启标 failed；产物保留 TTL |

---

## 14. 复用优先走查

```
【复用优先走查】需求：Nano Banana 3 本地优先混合工作台
第1级 本地库：
  - gpt-image-2.6-复刻：FastAPI + 静态前端 + SSE + 设置页 + 测试骨架（只读参考）
  - AgnesAPI一键集合：蒙版编辑器、对比滑块、估算式进度条、下载封装
  - QianP图：图层渲染/导出、SVG 解析/矢量化、端侧分割思路
  - QianLoop：Python 多 Key 池
  - 谣言识别器：SSRF 防护抓取
  - Qian嗅嗅：AI JSON 多级容错解析
  - UI设计规范：Vercel/OpenAI 风格 DESIGN.md
  - 人类保留地：spec/plan/ji 模板
测试：候选资产在 M0 编码前完成最小冒烟并记录结果；M1/M2 只复用已通过项。
结论：优先复用上述资产；本地模型管线、Baidu Unlimited-SVG、See-through、CatVTON、Qwen3 集成为新开发，完成后回收入库。
```

**复用冒烟清单**（M0 gate，编码前完成并记录；M9 只保留证据）：

- Agnes 蒙版编辑器：最小页面画/擦/导出 mask；坐标缩放正确。
- 对比滑块：触摸/键盘/双击回中。
- QianLoop Key 池：Python 冒烟；429 冷却/恢复。
- 谣言识别器 SSRF：私网/环回/DNS 重绑定拒绝。
- Qian嗅嗅 JSON：五种非法输入解析。
- 参考项目骨架：启动/健康检查/SSE。

---

## 15. 附录

### 15.1 官方来源（访问日期 2026-12-10）

- Google Blog：`https://blog.google/innovation-and-ai/products/gemini-app/nano-banana-3-gemini-app/`
- Google Cloud 公告：`https://cloud.google.com/blog/products/ai-machine-learning/announcing-nano-banana-3`
- 开发者指南：`https://cloud.google.com/blog/topics/developers-practitioners/devs-guide-to-nano-banana-3`
- 提示词指南：`https://cloud.google.com/blog/products/ai-machine-learning/ultimate-prompting-guide-for-nano-banana`
- 模型页：`https://docs.cloud.google.com/gemini/platform/models/gemini/nano-banana-3`
- Gemini API 图像生成：`https://ai.google.dev/gemini-api/docs/image-generation`
- 能力文档：
  - `https://docs.cloud.google.com/gemini/platform/models/capabilities/transparent-images`
  - `https://docs.cloud.google.com/gemini/platform/models/capabilities/svg-layering`
  - `https://docs.cloud.google.com/gemini/platform/models/capabilities/mask-edit-images`
  - `https://docs.cloud.google.com/gemini/platform/models/capabilities/upscale-images`
  - `https://docs.cloud.google.com/gemini/platform/models/capabilities/gemini-edit-images`
  - `https://docs.cloud.google.com/gemini/platform/models/capabilities/video-to-image-generation`
  - `https://docs.cloud.google.com/gemini/platform/models/capabilities/generate-virtual-try-on-images`
- 定价：`https://ai.google.dev/gemini-api/docs/pricing`

### 15.2 本地模型参考（访问日期 2026-12-10）

- BiRefNet：`https://github.com/ZhengPeng7/BiRefNet`（MIT）
- SAM 2：`https://github.com/facebookresearch/sam2`（Apache 2.0）
- GroundingDINO：`https://github.com/IDEA-Research/GroundingDINO`（Apache 2.0）
- Florence-2：`https://huggingface.co/microsoft/Florence-2-large`（MIT）
- Depth Pro 2：以 Apple 官方仓库/模型卡为准（Apple 研究许可；链接待 M0 核对）
- Depth Anything V2：`https://github.com/DepthAnything/Depth-Anything-V2`（Small: Apache 2.0；Base/Large/Giant: CC-BY-NC-4.0）
- DSINE：`https://github.com/baegwangbin/DSINE`（Imperial 非商用）
- LaMa：`https://github.com/advimman/lama`（代码 Apache 2.0；权重/Places2 非商用）
- PaddleOCR：`https://github.com/PaddlePaddle/PaddleOCR`（Apache 2.0）
- See-through：`https://github.com/shitagaki-lab/see-through`（代码 Apache 2.0；权重 OpenRAIL++/RAIL-M）
- Baidu Unlimited-SVG：`https://github.com/baidu/Unlimited-SVG`（MIT；BF16 6.7GB；官方建议 12–24GB）
- CatVTON：`https://github.com/Zheng-Chong/CatVTON`（CC BY-NC-SA 4.0）
- vtracer：`https://github.com/visioncortex/vtracer`（MIT）
- Qwen3：`https://github.com/QwenLM/Qwen3`（Apache 2.0）
- PyMuPDF：`https://github.com/pymupdf/PyMuPDF`（AGPL-3.0）

### 15.3 待实测/待确认（M0/M2 gate）

1. 用户 API 端点是否支持 `/images/edits`、mask、多参考图、尺寸参数；真实 Key 探针。
2. RTX 4060 8GB 下各模型峰值 VRAM/耗时；4GB 档实际可用组合。
3. See-through NF4 在 Windows 8GB 的稳定性；block-swap 回退。
4. Baidu Unlimited-SVG GGUF Q8/Q4 在 8GB 的加载方式与速度；默认是否 12GB。
5. DSINE 在 8GB 的峰值显存。
6. CatVTON 在 8GB 的实际分辨率/速度。
7. Qwen3-4B 与视觉模型共存时的显存策略。
8. 字体匹配与 SVG 文字层的可用字体清单。
9. 模型下载源的具体 repo/revision/文件名/SHA256。
10. `models/manifest.json` 实际条目与校验值。

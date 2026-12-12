<div align="center">

# 复刻NanoBanana3核心功能工作台

**让非 Nano Banana 3 的模型，也能在图像编辑的迭代过程中为创意人员提供更高的准确性和一致性，无需妥协即可获得专业级效果。**
—— 白小谦

[![License: AGPL v3](https://img.shields.io/badge/License-AGPL_v3-blue.svg)](LICENSE)
![Python](https://img.shields.io/badge/Python-3.10--3.12-blue)
![Platform](https://img.shields.io/badge/Platform-Windows%20%7C%20Linux%20%7C%20macOS-lightgrey)
![Tests](https://img.shields.io/badge/pytest-41%20passed-brightgreen)

**[English](README_EN.md)** ｜ 中文

一个**本地优先、单一大工作台**的开源图像工作台：像和 AI 对话一样，在同一条消息流里完成生成、精准编辑、抠图、图层拆解、分层 SVG、深度/法线感知、试穿、故事板与 PDF 参考。生成式画图交给任意 OpenAI 兼容 API，所有"精准"的部分（蒙版、分割、补全、合成、感知）全部由**本地开源模型**完成。

| 工作台                                          | 法线画廊                                        |
| -------------------------------------------- | ------------------------------------------- |
| ![工作台](docs/images/screenshot_workbench.png) | ![法线画廊](docs/images/screenshot_gallery.png) |

</div>

---

## 目录

- [它是什么](#它是什么)
- [功能总览](#功能总览)
- [快速开始](#快速开始)
- [能力详解（逐项对标）](#能力详解逐项对标)
  - [1. 透明抠图](#1-透明抠图)
  - [2. 精准蒙版编辑](#2-精准蒙版编辑)
  - [3. 多轮编辑与一致性](#3-多轮编辑与一致性)
  - [4. 对象分割：点选 + 文本目标](#4-对象分割点选--文本目标)
  - [5. 图层拆解（照片）](#5-图层拆解照片)
  - [6. 分层 SVG](#6-分层-svg)
  - [7. 稠密感知：深度 / 法线 / 实例](#7-稠密感知深度--法线--实例)
  - [8. 法线画廊：2.5D 模型 + 自由光源](#8-法线画廊25d-模型--自由光源)
  - [9. 多参考图合成](#9-多参考图合成)
  - [10. 文字渲染与替换](#10-文字渲染与替换)
  - [11. 虚拟试穿](#11-虚拟试穿)
  - [12. 动漫分层（实验性）](#12-动漫分层实验性)
  - [13. 故事板](#13-故事板)
  - [14. PDF 参考](#14-pdf-参考)
  - [15. 历史记录与撤销](#15-历史记录与撤销)
- [完整效果真实对照（同输入实测）](#完整效果真实对照同输入实测)
- [消融实验（组件贡献量化）](#消融实验组件贡献量化)
- [API](#api)
- [架构](#架构)
- [模型权重与许可](#模型权重与许可)
- [安全](#安全)
- [测试](#测试)
- [已知限制](#已知限制)
- [致谢](#致谢)
- [许可](#许可)

---

## 它是什么

- **一个工作台，不是一堆工具**：中央对话流 + 底部输入框；10 个工具（抠图 / 精准编辑 / 点选对象 / 图层 / 动漫分层 / SVG / PDF / 故事板 / 感知 / 试穿）都是输入框旁的 chip 或抽屉，不跳页。
- **API 只负责"画"**：接入任意 OpenAI 兼容生图/编辑端点；多 Key 自动 Least-Used 轮询、429 冷却、401/403 失效标记。
- **本地模型负责"准"**：BiRefNet 抠图、SAM 点选/框选、GroundingDINO 文本目标检测、Depth Anything 深度、DSINE 法线、RapidOCR 文字、LaMa 补全、百度 Unlimited-SVG 矢量化——蒙版外逐像素不变，是这套工作台的核心承诺。
- **非商用优先**：代码 AGPL-3.0-or-later；模型权重按各自许可，详见 [NOTICE](NOTICE)。

## 功能总览

| 能力         | 方案                                                    | 状态     |
| ---------- | ----------------------------------------------------- | ------ |
| 文生图 / 全图编辑 | OpenAI 兼容 Provider，多参考图                               | ✅      |
| 精准蒙版编辑     | 本地画笔蒙版 → API 编辑 → 本地合成；蒙版外 diff=0                     | ✅      |
| 点选对象       | SAM ViT-B 点提示                                         | ✅      |
| 文本目标分割     | GroundingDINO Tiny + SAM                              | ✅      |
| 透明抠图       | BiRefNet General + alpha 精修                           | ✅      |
| 图层拆解（照片）   | DINO+SAM+OCR；背景 median/edge/LaMa 补全                   | ✅      |
| 分层 SVG     | 百度 Unlimited-SVG（Q4 GGUF，8GB/CPU 可跑）+ OCR 真实 `<text>` | ✅      |
| 稠密感知       | Depth Anything V2 Small + DSINE v02 法线 + SAM 实例       | ✅      |
| 多参考图合成     | Provider 多图                                           | ✅      |
| 虚拟试穿       | Provider 参考图模式（人像 + 服装）                               | ✅      |
| 故事板        | 文本模型分镜（可选）→ 逐场景生成 + 自包含 HTML                     | ✅      |
| 自然语言任务链 | 文本模型拆解 → 顺序执行 编辑/抠图/合成/感知/入画廊             | ✅      |
| 实时工作流图谱 | 任务 SSE 驱动的树状图谱，平移/缩放/折叠/HTML 导出              | ✅      |
| PDF 参考     | PyMuPDF 渲染 + 页面文本 + 设为底图                              | ✅      |
| 历史记录与撤销    | SQLite 会话/消息持久化，一轮一键撤销                                | ✅      |
| 动漫语义分层     | See-through LayerDiff3D NF4（8GB 技术跑通）                 | ⚠️ 实验性 |

> 官方案例复现记录见 [docs/OFFICIAL_CASES.md](docs/OFFICIAL_CASES.md)（对标官方 10 例 **10/10 通过**），复杂案例成绩单见 [docs/COMPLEX_CASES.md](docs/COMPLEX_CASES.md)。

## 快速开始

### 环境

- Python 3.10–3.12
- 一个 OpenAI 兼容生图/编辑端点 + API Key（任选服务商）
- 可选 GPU：8GB 显存已验证（RTX 4060 Laptop）；CPU 也能跑（SVG 矢量化、LaMa、OCR 均有 CPU 路径）
- 磁盘：本地权重约 13GB（`models/` 目录，可用 `NB_MODELS_DIR` 指到任意大盘）

### 安装

```bash
git clone <your-repo-url>
cd <repo>
pip install -r requirements.txt
```

> 需要 CUDA 时安装对应 torch 轮子，例如：
> `pip install --index-url https://download.pytorch.org/whl/cu121 torch==2.5.1 torchvision==0.20.1`

### 配置

```bash
cp config.example.yaml config.yaml    # Windows 用 copy
```

编辑 `config.yaml`，填入你的 Provider 端点与 Key：

```yaml
providers:
  - name: my-provider
    base_url: https://api.example.com/v1
    api_keys: ["sk-..."]          # 或 key_file: my-keys.txt（已 gitignore）
    model: your-image-model
    text_model: ""            # 可选：文本模型（故事板分镜设计），留空=模板分镜
    edit_style: generations_extra_body
    max_concurrency: 20           # 硬上限 20
rate_limit:
  max_concurrency: 20             # 同时最多 20 个请求
  batch_size: 20                  # 每 20 次请求休息一次
  cooldown_seconds: 60            # 休息 60 秒
local:
  models_dir: models              # 或 NB_MODELS_DIR 环境变量
```

> `config.yaml`、Key 文件、`data/`、`models/` 都已在 [.gitignore](.gitignore)，不会被提交。

### 下载本地权重

```bash
python scripts/download_weights.py --list
python scripts/download_weights.py --all      # ModelScope 快照 + DSINE/LaMa 直链
```

权重根目录解析顺序：`NB_MODELS_DIR` 环境变量 → 存在则沿用 `G:/modle`（历史机器）→ 项目内 `models/`。下载脚本只写固定子目录，不拼接请求数据。

| 模型                      | 目录                               | 用途                |
| ----------------------- | -------------------------------- | ----------------- |
| BiRefNet General        | `models/birefnet`                | 抠图 / 透明背景         |
| SAM ViT-B               | `models/sam-vit-base`            | 点选 / 框选 / 实例 mask |
| GroundingDINO Tiny      | `models/grounding-dino-tiny`     | 文本目标检测            |
| Depth Anything V2 Small | `models/depth-anything-v2-small` | 深度                |
| DSINE v02               | `models/dsine`                   | 表面法线（非商用）         |
| LaMa ONNX               | `models/lama`                    | 复杂背景/文字补全（CPU）    |
| Unlimited-SVG Q4_K_M    | `models/unlimited-svg-q4`        | 对象层矢量重绘（8GB/CPU）  |
| Unlimited-SVG BF16（可选）  | `models/unlimited-svg`           | 大显存官方权重           |
| See-through NF4         | `models/see-through/...`         | 动漫分层（实验性）         |

### 启动

```bash
python run.py        # http://127.0.0.1:8266
# Windows 一键启动：双击 start.cmd
```

首次打开浏览器会自动完成会话握手；右上角设置可填 Base URL / 模型 / 文本模型（故事板分镜，可选）/ Key / 代理。Unlimited-SVG（分层 SVG）与 DSINE（法线）还需两步可选安装，见 [docs/OFFICIAL_CASES.md](docs/OFFICIAL_CASES.md) 与脚本注释：`llama.cpp` 补丁编译 → `python scripts/install_svg_cli.py`，DSINE 权重 → `python scripts/convert_dsine.py` → `python scripts/install_dsine_cache.py`。

## 能力详解（逐项对标）

> 每一章都是**同一输入 / 同一 prompt 的三方对照**：左栏为 Google 官方示例的**输入**（© Google），中栏为 Google 公布的 **Nano Banana 3（AA-Image-T2I v2.1排名第5） 官方输出**，右栏为**本工作台在同一输入上的本地输出，使用模型为agnes-image-2.1-flash（AA-Image-T2I v2.1排名第87名开外）**。中栏素材仅作能力对照，版权归原作者；对照是逐项的，不是盲测 A/B。

### 1. 透明抠图

同一输入：官方"提取单个对象"示例的同一台咖啡机。NB3 原生输出画布对齐的 RGBA；本工作台用 **BiRefNet General** 抠图 + alpha 精修，边缘、金属反光与蒸汽完整保留，直接可比。

![透明抠图对比](docs/images/compare_transparent.png)

### 2. 精准蒙版编辑

同一输入 + 同一蒙版 + 同一 prompt（官方文档原文）：把开裂的蓝色马克杯换成带叶纹的陶土杯。NB3 与本工作台的结果几乎一致；本工作台的合成由本地完成，**蒙版外逐像素 diff=0**，并支持羽化、收缩、色彩/背景匹配。

![精准编辑对比](docs/images/compare_mask_edit.png)

### 3. 多轮编辑与一致性

同一输入、同一轮任务：把官方第一轮生成的 EN 信息图**全文翻译成西语**且版式不变。NB3 官方第二轮完成全文翻译；本工作台通过 Provider 调用完成同一任务——大部分标签正确翻译，个别词有瑕疵（如 RECIPE CARD 未译、个别拼写错误），这是当前接入 Provider 的指令跟随差距，详见[完整效果真实对照](#完整效果真实对照同输入实测)。

![多轮编辑对比](docs/images/compare_multiturn.png)

### 4. 对象分割：点选 + 文本目标

同一输入：官方客厅场景 + 同一目标列表（armchair / floor lamp / potted plant）。NB3 与本工作台（GroundingDINO Tiny + SAM ViT-B）都输出画布对齐的 RGBA cutout；扶手椅、落地灯、龟背竹三件主体全部命中。

![对象分割对比](docs/images/compare_segment.png)

### 5. 图层拆解（照片）

同一输入：官方 Kyoto 海报。NB3 拆出背景/中景/前景/文字四层；本工作台对**同一张海报**拆出补全背景（鸟居被 LaMa 干净重建）、猫、鸟居、灯笼等对象层与 KYOTO/JAPAN 文字层，输出 `layers.json` + 每层 PNG + 合成校验图。

![图层拆解对比](docs/images/compare_layers.png)

### 6. 分层 SVG

同一输入：官方 SVG 章节的源图（Paris Jazz 2026 海报）。官方未公开 SVG 输出图，因此以**同一源图的渲染还原度**为对照标准：本工作台用**百度 Unlimited-SVG Q4** 矢量重绘对象 + OCR 真实 `<text>`，渲染结果与源图逐块对齐。

![分层SVG对比](docs/images/compare_svg.png)

### 7. 稠密感知：深度 / 法线 / 实例

三组同一输入：① 官方裂纹肖像 → 法线：NB3 的 3D 浮雕风与 **DSINE v02** 的法线结构一致；② 官方卧室 → 深度：**Depth Anything V2** 与 NB3 through-glass 深度同样分出窗外/室内层次（配色方案不同）；③ 官方玉米图 → 实例：NB3 逐粒分割，SAM ViT-B 只能分出大颗粒/苞叶——**这是已知的真实差距**，如实展示。

![稠密感知对比](docs/images/compare_perception.png)

### 8. 法线画廊：2.5D 模型 + 自由光源

本工作台独有：所有感知结果变成**可交互的 2.5D 模型**。深度重建位移网格、原图着色、法线可切换；默认四盏方向光，用户可自由添加方向光/点光源、改颜色强度、点模型放灯、拖动光点。

![法线画廊](docs/images/screenshot_gallery.png)

### 9. 多参考图合成

同一官方 prompt、同类任务结构：官方示例是 **5 张人物参考 → "An office group photo of these people, they are making funny faces."**（办公室合影，5:4）。官方的 5 张人物参考图未公开，因此左栏是**AI 生成的 5 张人物参考**——不同年龄/性别/族裔的正脸棚拍肖像（不使用真人照片、不用背身视角，避免肖像权问题），右栏为本工作台生成的办公室合影：以官方 prompt 原句开头，实测需要追加「五人全员出现（点名各自特征）+ 真实办公场景（隔间/白板/办公桌）」的约束才能五人齐全、场景成立，参考中的人物身份都保留在合影里。此前误放在这里的天气卡片，实为官方「Grounding with Google Search」示例，已更正。

**加难度：三参考异构融合**——场景海报（Kyoto）+ 人物 + 红 T 恤三张不同类型的参考，要求男主**穿着参考 2 的衣服、站进参考 1 的海报场景、并融入海报的插画风格与光影**。实测关键点：场景参考放第一位可锚定画风；脸/眼镜与服装细节均保真。官方没有对应难度的公开示例，属于本工作台超出官方示例范围的能力演示。

![多参考对比](docs/images/compare_multiref_v3.png)

![三参考融合](docs/images/compare_multiref_hard.png)

### 10. 文字渲染与替换

同一官方 prompt（kawaii 红熊猫贴纸，含"背景必须为白色"）直接文生图：NB3 官方输出与本工作台输出同题对照——主体、竹帽、竹叶、粗描边、赛璐璐上色等要素一致。

![文字对比](docs/images/compare_text.png)

### 11. 虚拟试穿

官方未公开试穿示例图，右栏展示完整链路：人像 + 服装两张输入 → 保持人姿、背景与光影的试穿输出；本地 CatVTON 待接入。

![试穿对比](docs/images/compare_tryon.png)

### 12. 动漫分层（实验性）

NB3 没有公开对应示例。本工作台接入 **See-through LayerDiff3D NF4**（ModelScope 权重 + 独立 venv + CPU offload），8GB 显存 640 分辨率可抽出 24 层语义层（头发/眼睛/服装/饰品…）。**质量说明**：小层会错位/幻觉，官方 1280 的干净分层需要 12GB+，当前标记为实验性。

![动漫分层](docs/images/compare_anime.png)

### 13. 故事板

同一输入与同一 prompt：官方角色参考图 + 官方 prompt（"Make a 3 panel comic in a gritty, noir art style…"）。NB3 与本工作台都生成三格黑色漫画，且**同一角色（白框眼镜）在每格中保持一致**。

工作台「故事板」抽屉：输入一句 brief、选 4–12 个场景；**后台可配置文本模型（设置 → 文本模型，OpenAI 兼容 `/chat/completions`）先设计分镜**——保持角色/场景/画风一致、镜头语言有变化，输出结构化分镜 JSON；未配置或设计失败时自动回退 brief 模板拆分。随后逐场景生成（实时进度）→ 场景网格 + 一键「打开 HTML 故事板」+ 下载 `storyboard.json`（含 `planner: llm:<模型名> / template` 标记）；每个场景可「继续编辑」。

![故事板对比](docs/images/compare_storyboard.png)

![故事板抽屉](docs/images/screenshot_storyboard_drawer.png)

### 14. PDF 参考

工作台「PDF」抽屉：上传 PDF（≤20 页 / 50MB）→ 页面缩略图 → 单页旋转 → 「设为底图」直接进入对话编辑；含页面文本预览。

![PDF 抽屉](docs/images/screenshot_pdf_drawer.png)

### 15. 历史记录与撤销

每轮对话（用户消息、附件、产物）自动写入本地 SQLite（`data/history.db`），刷新/重启自动恢复最近会话；历史面板支持删除、重命名、**一键撤销上一轮**（删除最后一条用户消息及其全部产物）。

![历史与撤销](docs/images/screenshot_history.png)

## 完整效果真实对照（同输入实测）

### 对照方法

- **同一输入**：除纯生成类任务外，所有案例都从 Google Cloud 官方文档公开的 NB3 示例图中裁取**原始输入**（咖啡机场景、客厅、Kyoto 海报、裂纹肖像、卧室、玉米图、Paris Jazz 海报、EN 信息图、漫画角色参考），在本工作台用同一条 API / 本地管线重跑。
- **同一 prompt**：需要 Provider 的任务（蒙版编辑、多轮翻译、贴纸/漫画生成）使用官方文档**原文 prompt**；蒙版编辑连二值蒙版都用官方原图。
- **不依赖 NB3 API**：右栏全部来自本仓库代码 + 本地开源权重（BiRefNet/SAM/GroundingDINO/DSINE/Depth Anything/RapidOCR/LaMa/Unlimited-SVG）+ 你自己配置的 Provider。
- 官方示例图 © Google，仅作能力对照，版权归原作者（见 [NOTICE](NOTICE)）。

### 同输入对照总表

| #   | 能力        | 同一输入                             | Nano Banana 3 官方输出                 | 本工作台输出                                                                                     | 结论           |
| --- | --------- | -------------------------------- | ---------------------------------- | ------------------------------------------------------------------------------------------ | ------------ |
| 1   | 透明抠图      | 官方"提取单个对象"示例的咖啡机场景               | 画布对齐 RGBA，边缘干净                     | BiRefNet General：金属反光、蒸汽、把手完整，边缘干净                                                         | ✅ 可比         |
| 2   | 精准蒙版编辑    | 官方开裂蓝杯照片 + 官方二值蒙版 + 官方 prompt 原文 | 陶土杯 + 叶纹，光照匹配                      | 结果与官方几乎一致；本地合成保证**蒙版外逐像素 diff=0**                                                          | ✅ 可比         |
| 3   | 多轮（EN→ES） | 官方第 1 轮 EN 信息图                   | 第 2 轮全文西语，版式插图不变                   | 大部分标签正确翻译（LUZ SOLAR / AGUA / HORNEANDO / PLATO TERMINADO / OXÍGENO…）；RECIPE CARD 未译、个别拼写错误 | ⚠️ 有差距       |
| 4   | 对象分割      | 官方客厅场景 + 同目标列表                   | 3 个画布对齐 cutout，边缘极净                | GroundingDINO+SAM：3/3 命中（扶手椅/落地灯/龟背竹），边缘良好；DINO 多给 2 个重复框，按目标名对齐                           | ✅ 接近         |
| 5   | 图层拆解      | 官方 Kyoto 海报                      | 4 层语义分层（背景/中景/前景/标题框）              | 背景 LaMa 重建（鸟居干净移除）+ 猫 + 鸟居 + 灯笼对象层 + KYOTO/JAPAN 文字层；层数更多、语义分组弱于官方                         | ✅ 接近         |
| 6   | 分层 SVG    | 官方 Paris Jazz 源图                 | 官方未公开 SVG 输出图                      | Unlimited-SVG Q4 矢量对象 + OCR 真实 `<text>`；渲染与源图逐块对齐                                          | ✅ 接近（按还原度对照） |
| 7   | 法线        | 官方裂纹肖像                           | 3D 浮雕风法线                           | DSINE v02：面部起伏与纸纹结构一致，配色更淡                                                                 | ✅ 可比         |
| 8   | 深度        | 官方卧室（落地窗外为河景）                    | through-glass / first-surface 两种模式 | Depth Anything V2：窗外/窗框/室内层次与官方一致；无穿玻璃模式，配色方案不同                                            | ✅ 接近         |
| 9   | 逐粒实例分割    | 官方玉米图                            | 每粒玉米独立掩码（数百粒）                      | SAM ViT-B 只能分出苞叶/局部大块，远弱于官方                                                                | ❌ 真实差距       |
| 10  | 贴纸生图      | 官方 prompt（kawaii 红熊猫贴纸）          | 官方贴纸输出                             | 同 prompt Provider 输出：主体/竹帽/竹叶/粗描边/赛璐璐上色一致，画风不同                                             | ✅ 可比         |
| 11  | 三格漫画      | 官方角色参考图 + 官方 prompt              | 三格 noir 漫画，含对白气泡与叙事                | 三格 noir 漫画，**同一角色跨格一致**；无对白气泡、叙事性稍弱                                                        | ✅ 可比偏弱       |
| 12 | 多参考合成（5 人物参考→合影 + 三参考异构融合） | 官方 prompt 原文 + AI 生成的 5 张人物参考；另做 场景+人物+服装 三参考融合加难度 | 官方输出：办公室搞怪合影（5:4） | 同 prompt 生成办公室群像，参考人物身份保留；三参考融合中脸/眼镜、红 T 恤、海报场景与画风全部保真 | ✅ 可比偏弱（人物身份不同）；加难度项 **超出官方公开示例** |
| 13  | 虚拟试穿      | 官方未公开示例图                         | —                                  | 人像+服装→试穿完整链路，保持人姿/背景/光影                                                                    | ➖ 无法对照       |
| 14  | 动漫分层      | NB3 无对应公开示例                      | —                                  | See-through NF4 抽出 24 层语义层（8GB/640）                                                        | ⚠️ 实验性       |

### 逐案例实测细节

**#1 透明抠图（咖啡机）** — 用官方场景中同一主体的裁切作为输入。BiRefNet 的 alpha 边缘在金属高光和蒸汽柱上没有毛边；与官方差异仅在画布：官方输出画布对齐全图，我们的抠图工具同样支持画布对齐（见对象分割案例）。

**#2 精准蒙版编辑（马克杯）** — 输入、蒙版、prompt 三者都取自官方文档原文。两边都把蓝杯换成带叶纹的哑光陶土杯并匹配车间光照；本工作台结果与官方肉眼几乎一致。差异在机制：我们的合成在本地完成，蒙版外逐像素回填原图（`diff=0` 由测试保证），并提供羽化/收缩/色彩匹配/背景匹配开关。

**#3 多轮 EN→ES（信息图）** — 同一轮任务：只把文字译成西语、版式插图不动。NB3 官方第 2 轮完成全文翻译。我们的 Provider（generations_extra_body 编辑风格）直接下指令时曾忽略翻译；改用**逐词映射 prompt** 后大部分标签翻译成功（标题、LUZ SOLAR、AGUA、HORNEANDO、PLATO TERMINADO、OXÍGENO、AZÚCAR/ENERGÍA 等），仍剩 RECIPE CARD 未译与个别拼写错误。结论：架构支持该任务，差距在 Provider 的指令跟随能力；换更强的 Provider 端点即可改善。

**#4 对象分割（客厅）** — 同一场景、同一目标列表。三件主体全部命中且画布对齐；边缘不及官方极致干净，但产品级可用。GroundingDINO 对 "floor lamp" 给出 2 个重复框，管线按目标名对齐输出（`detections.json` 可核对）。

**#5 图层拆解（Kyoto 海报）** — 同一张海报。官方拆成 4 层语义层；我们拆出：补全背景（鸟居被 LaMa 干净移除、石板路完整）、猫、鸟居、石灯笼对象层与 KYOTO/JAPAN 文字层。我们的对象层更多、更碎（不强制语义分组），背景补全在样本边缘有轻微涂抹，整体可用度接近。

**#6 分层 SVG（Paris Jazz）** — 官方没有公开 SVG 输出图，因此对照标准是"同一源图的渲染还原度"。Unlimited-SVG Q4 重绘的萨克斯/色块/月亮与源图逐块对齐，PARIS JAZZ 2026 与 EDITION XXVIII 行由 OCR 还原为真实可编辑 `<text>`。

**#7 法线（裂纹肖像）** — 同一输入。NB3 的法线是"3D 浮雕"风格（高饱和）；DSINE v02 输出的面部起伏、卷发轮廓、纸纹褶皱与官方结构一致，仅配色/饱和度不同。法线是几何数据，结构一致即功能等价。

**#8 深度（卧室）** — 同一输入。官方提供 through-glass（透过玻璃看室外）与 first-surface 两种模式；Depth Anything V2 的结果同样分出窗外远景/窗框/室内近景三层结构，但无穿玻璃开关、配色方案不同（紫-橙 vs 绿-红）。深度支持 16-bit 导出。

**#9 逐粒实例分割（玉米）** — 同一输入，也是全部对照里差距最大的一项：NB3 给出每粒玉米的独立掩码（数百粒），SAM ViT-B 只能分出苞叶和个别大块。这是模型能力差距，不是管线缺陷，如实展示；密集小目标实例分割需要更强分割模型。

**#10 贴纸（同 prompt 生图）** — 官方 prompt 原文（含"背景必须为白色"）。两边输出要素一致：红熊猫、竹帽、竹叶、粗描边、赛璐璐上色、白底；画风差异来自所接入的模型本身，换任何 OpenAI 兼容端点即可改变画风。

**#11 三格漫画（同 prompt + 同角色参考）** — 官方角色参考图 + 官方 prompt 原文（含原有的 "humurous" 拼写）。两边都生成三格黑白 noir 漫画；我们这边**同一张脸/眼镜/发型跨格一致**，但缺少对白气泡、叙事幽默感弱于官方。角色一致性已达到，文字气泡依赖 Provider 能力。

**#12 多参考（AI 生成 5 人物参考→合影 + 三参考异构融合）** — 官方示例：5 张人物参考 + prompt "An office group photo of these people, they are making funny faces." 输出办公室合影（5:4）。官方的人物参考图未公开，无法逐像素同输入；我们先用 Provider 生成 5 张不同年龄/性别/族裔的**正脸棚拍人物肖像**（不使用真人照片、不用背身视角），再以它们为参考、**同一 prompt、同一任务结构**生成办公室群像，参考中的人物身份都保留在合影里。加难度项：场景海报（Kyoto）+ 人物 + 红 T 恤三张异构参考融合——实测参考顺序影响很大（场景参考放首位可锚定画风），最终脸/眼镜、服装颜色剪裁、海报场景与插画光影全部保真。另注：此前误用于此案例的天气卡片实为官方 Google 搜索 grounding 示例，已更正。

**#13 试穿 / #14 动漫分层** — 官方未公开可复用输入，展示完整链路；动漫分层为 See-through NF4 实验性能力（8GB/640 跑通 24 层，1280 需 12GB+）。

### 已知差距汇总

1. **逐粒实例分割**：SAM ViT-B 无法逐粒分割（#9），需要更强分割模型（如 SAM2 或专用实例模型）。
2. **整图文字改写的指令跟随**：多轮 EN→ES 依赖 Provider；直接指令会被忽略，需要逐词映射 prompt 才能稳定（#3）。
3. **穿玻璃深度**：Depth Anything V2 无 first-surface/through-glass 模式开关（#8）。
4. **复杂插画大面积补全**：LaMa 在人物/动物大洞会留残影（复杂案例 C5 = 3.2）；NB3 为生成式补全。
5. **拥挤场景小目标**：遮挡与小型目标检测弱于 NB3（复杂案例 C4 = 3.0）。
6. **漫画对白气泡与叙事**：Provider 生图能力边界（#11）。

### 官方案例与复杂案例计分

- 官方 10 例 **10/10 通过**（sticker / segment / layers / svg / perceive / multiref / tryon / pdf / text / multiturn），SVG 案例 `engine=unlimited-svg-q4`、法线 `normals=dsine`、图层背景 `background_inpaint=uniform`，明细与日志见 [docs/OFFICIAL_CASES.md](docs/OFFICIAL_CASES.md)。
- 复杂案例 C1–C11 计分（透明抠图 4.5–4.8、两轮编辑 4.7、多参考 4.6、SVG 4.2、法线 4.7、拥挤分割 3.0、插画分层 3.2、动漫分层 2.5）见 [docs/COMPLEX_CASES.md](docs/COMPLEX_CASES.md)。

## 消融实验（组件贡献量化）

上面回答了「和 Nano Banana 3 比怎么样」，这一章回答「**工作台自己的每个组件值不值**」：每组消融只关掉/替换一个组件，其余保持不变，全部为真实运行数据（复现脚本思路见下）。

### 消融总表

| # | 消融对象 | 对照设置 | 实测指标 | 结论 |
|---|---|---|---|---|
| A1 | 本地蒙版合成 | 仅 Provider 输出 vs 本地合成（官方马克杯任务，关闭色彩匹配） | 蒙版外改动像素：**0.00%**（本地合成） vs **57.7%**（仅 Provider，平均绝对差 37） | 本地合成是“蒙版外不变”的保证来源 |
| A2 | 背景补全分档 | 同一 Kyoto 海报、同一对象并集洞（24,318 px）：不补全 / median / edge / LaMa | 耗时 0 / 0.01s / 0.01s / 34.9s；洞区纹理起伏 66.0 / 35.1 / 31.3 | median 快但平；edge 适合渐变；LaMa 最平滑但贵 3500 倍——按背景方差自动分档是必要的 |
| A3 | DSINE 法线 | DSINE v02 vs 深度梯度回退（同一肖像） | 两法平均夹角 29.7°；<30° 占 65.5%、<15° 仅 28.9% | 回退可用但曲面细节大量丢失；DSINE 不可替代 |
| A4 | Unlimited-SVG 矢量化 | 位图嵌入 SVG vs 矢量对象（同一 Kyoto 海报） | 位图臂 **0 条 `<path>`**（1191KB 位图）；矢量臂 **21 条真实 `<path>` + 真实 `<text>`**（1203KB） | 矢量臂体积相当，但对象可编辑、可任意分辨率缩放；位图臂只是“包了 SVG 壳的 PNG” |
| A5 | 文本改写 prompt 策略 | 参考图模式+直译指令 vs 编辑+逐词映射（同一 EN→ES） | OCR 计西语标签 1→4、英语残留 6→1 | 直译指令被 Provider 忽略；逐词映射是当前 Provider 下的必要策略 |
| A6 | 多参考顺序 | 人物参考在前 vs 场景参考在前（同一三参考融合） | 输出与场景参考的调色板余弦相似度 0.959 → **0.980** | 场景参考放首位锚定画风；顺序是自由变量里的关键一档 |

### 复现说明

- A1/A4/A5/A6 走本仓库 REST API（`/api/v1/edit`、`/api/v1/svg`、`/api/v1/generate`），A2/A3 直接调用 `app/pipelines`（`InpaintBackend` 三档、`PerceptionBackend.normals` 与 `_depth_normals`）。
- 指标口径：A1 为蒙版外逐像素比较（tol=8 与严格 0 两种均报）；A2 纹理起伏为洞区拉普拉斯标准差（越低过渡越自然）；A3 为两法单位法线的夹角分布；A4 统计 `<path>`/`<text>` 与文件体积；A5 用本地 RapidOCR 计数西语/英语标签；A6 为 4096 桶 RGB 直方图余弦相似度。
- 硬件与环境同上表（RTX 4060 8GB / CPU LaMa ONNX），数字为单次运行结果，量级可复现。

## API

服务同时是本地 REST API，OpenAPI 文档：`http://127.0.0.1:8266/api/docs`。

| 方法               | 路径                                           | 说明                                                |
| ---------------- | -------------------------------------------- | ------------------------------------------------- |
| GET              | `/api/health`                                | 健康检查 + 版本 + Provider/模型/闸门状态                      |
| GET              | `/start.cmd`                                 | 下载一键启动脚本（免认证）                                     |
| GET/POST         | `/api/v1/history`                            | 历史会话列表 / 新建会话                                     |
| GET/DELETE/PATCH | `/api/v1/history/{id}`                       | 读取 / 删除 / 重命名会话                                   |
| POST             | `/api/v1/history/{id}/messages`              | 追加用户/助手消息                                         |
| **POST**         | **`/api/v1/history/{id}/undo`**              | **撤销最后一轮（用户消息+产物）**                               |
| POST             | `/api/v1/auth/start`                         | 浏览器会话握手（免认证）                                      |
| GET/POST         | `/api/v1/settings`                           | 配置读取/保存（Key 掩码回显）                                 |
| GET              | `/api/v1/keys`                               | Key 池状态                                           |
| POST             | `/api/v1/keys/reset`                         | 清零冷却/故障标记                                         |
| GET              | `/api/v1/models`                             | 模型 manifest/状态                                    |
| POST             | `/api/v1/generate`                           | 文生图 / 多参考                                         |
| POST             | `/api/v1/edit`                               | 区域编辑（edit/translate/recolor/restyle_text）         |
| POST             | `/api/v1/transparent`                        | 抠图（multipart 或 JSON base64）                       |
| POST             | `/api/v1/layers`                             | 照片图层拆解 / 动漫分层（mode=anime）                         |
| POST             | `/api/v1/svg`                                | i2svg / t2svg（Unlimited-SVG Q4）                   |
| POST             | `/api/v1/segment`                            | 点选（points）或文本目标（targets）                          |
| POST             | `/api/v1/perceive`                           | depth / instances / normals                       |
| POST             | `/api/v1/tryon`                              | 参考图试穿                                             |
| POST             | `/api/v1/storyboard`                         | brief → 逐场景故事板（可选文本模型分镜）                     |
| POST             | `/api/v1/pdf`                                | 上传 PDF；`GET /api/v1/pdf/{id}/pages[/...]` 页面读取/旋转 |
| GET              | `/api/v1/tasks/{id}` · `/events` · `/cancel` | 任务查询 / SSE / 取消                                   |
| GET              | `/api/v1/files/{task_id}/{name}`             | 下载产物                                              |

任务型端点返回 `202 {task_id}`；长任务用 SSE 或轮询；支持取消。

`/api/v1/edit` 的 `options`：`crop`、`crop_padding`、`feather_px`、`erode_px`、`color_match`、`background_match`。文字替换/插入对象建议 `crop=true` + `background_match=true`；蒙版外始终逐像素回填原图。

## 架构

```
static/            单页工作台（无构建）
static/gallery/    法线/深度 2.5D 画廊 + 光源工作室（Three.js 本地 vendor）
app/
  main.py          FastAPI + auth/CSRF/Origin + 静态托管
  auth.py          startup token / session / CSRF（SQLite）
  config.py        YAML 配置、Key 屏蔽、热更新
  keypool.py       Least-Used 轮询 / 429 冷却 / 失效标记
  ratelimit.py     全局 20 并发 + 每 20 次休息 60s
  provider.py      OpenAI 兼容 T2I/编辑/多参考
  tasks.py         任务/SSE/TTL
  history.py       会话/消息 SQLite 持久化 + 一轮撤销
  model_registry.py / model_paths.py
  pipelines/       matting / segmentation / detection / layers / anime_layers /
                   inpaint / svg_builder / unlimited_svg / perception / ocr / region_edit
scripts/           download_weights / convert_dsine / install_dsine_cache /
                   install_svg_cli / smoke_unlimited_svg / case_runner ...
tests/             41 个单测（pytest）
docs/              OFFICIAL_CASES / COMPLEX_CASES / SPEC / images
```

## 模型权重与许可

权重**不随仓库分发**，由 `scripts/download_weights.py` 按固定目录下载；每个模型按其自身许可使用。汇总表见 [NOTICE](NOTICE)：BiRefNet (MIT)、SAM (Apache-2.0)、GroundingDINO (Apache-2.0)、Depth Anything V2 Small (Apache-2.0)、DSINE（非商用研究）、LaMa（Apache-2.0 导出 / Places2 限制）、RapidOCR (Apache-2.0)、百度 Unlimited-SVG (MIT)、llama.cpp (MIT)、See-through（非商用研究）、PyMuPDF (AGPL)。

## 安全

- Key 只存服务端 `config.yaml` / `key_file`；前端只见掩码；日志脱敏。
- 默认绑定 `127.0.0.1`；startup Cookie + session + CSRF + Origin 校验。
- 请求闸门：全局并发 ≤20、每 20 次休息 60s（可在设置里调，但上限 20）。
- SVG 白名单清洗，禁止脚本/外链/事件；HTML 产物转义后 inline 下发。
- 下载脚本 HTTPS + 域名白名单 + 重定向校验；模型目录固定子目录，不拼接请求数据。

## 测试

```bash
python -m pytest -q      # 41 passed
```

另含 Playwright 浏览器验证（对话编辑、抽屉、画廊光源、历史恢复/撤销）与官方案例 runner（`python scripts/case_runner.py --case <name>`）。

## 已知限制

- Provider 免费档可能间歇 429；多 Key 轮询可缓解，额度耗尽仍会失败。
- 中文图内文字渲染可能乱码，建议逐字引用目标文案并人工验收。
- SAM ViT-B（非 SAM2）；动漫分层 8GB 档为实验性；本地 CatVTON 未接入。
- DSINE/LaMa/See-through 为非商用/研究许可，商用前请替换为可商用模型。
- Unlimited-SVG Q4 走 CPU 时单个对象层约 1.5–3 分钟，多对象线性变慢；CUDA 版 llama.cpp 可显著加速。
- 4GB 显存档未实机验证（BiRefNet 1024 峰值 3.2GB，需 768/512 + tiling）。

## 致谢

- 能力对照与官方示例图：Google Nano Banana 3 公开文档与示例（© Google，仅作能力对照，版权归原作者）。
- 开源模型：BiRefNet、SAM、GroundingDINO、Depth Anything V2、DSINE、LaMa、RapidOCR、百度 Unlimited-SVG、See-through、vtracer、PyMuPDF。
- 参考项目：`gpt-image-2.6-复刻` 的 UI 与开源交付形式。

## 许可

代码以 **AGPL-3.0-or-later** 发布，详见 [LICENSE](LICENSE)。开发者：**白小谦**；反馈：**qianxlfk@163.com**。

版本：**0.1.4**（唯一真源：[`app/__init__.py`](app/__init__.py)）。

# 官方案例运行报告（对标 Nano Banana 3 官方用例）

> 日期：2026-12-11 ｜ 环境：Windows、RTX 4060 Laptop 8GB、Python 3.12、torch 2.5.1+cu121、torchvision 0.20.1+cu121
> 项目：本仓库 ｜ 权重：`models/`（或 `NB_MODELS_DIR` 指向的目录） ｜ 运行方式：`python scripts/case_runner.py --case <name>`（每个案例独立进程，避免 8GB 显存同时驻留多个模型）
> 产物目录：`data/official/`

## 一、结果总览

| # | 案例 | 对应能力 | 结果 | 证据 |
|---|---|---|---|---|
| 1 | 透明贴纸 / 抠图 | F01 | ✅ 通过 | `data/official/sticker_source.png`、`sticker_transparent.png`；alpha extrema=(0,255) |
| 2 | 文本目标对象分割 | F16 | ✅ 通过 | `segment_overlay.png`、`segment_cutout_0.png`、`segment_cutout_1.png`；检出 a red apple 0.967 / a leaf 0.866 |
| 3 | 照片图层拆解 | F02 | ✅ 通过 | `layers_background.png`、`layers_composite.png`、`layers_layer_0.png`、`layers_text_0/1.png`、`layers_layers.json`；背景 `background_inpaint=uniform`，无径向伪影 |
| 4 | 分层 SVG（可编辑文字 + 纯矢量对象） | F03 | ✅ 通过 | `svg_layered.svg`、`svg_render.png`、`svg_layers.json`；2 个 `<text>`、5 个 `<g>`；`engine=unlimited-svg-q4`、warnings=[] |
| 5 | 稠密感知（深度/实例/法线） | F17 | ✅ 通过 | `perceive_depth_color.png`、`depth_16bit.png`、`normals.png`、`instances.png`、`perception.json`；`normals=dsine` |
| 6 | 多参考图合成 | F08 | ✅ 通过 | `multiref_generated.png`（苹果 + 海报版式合成为 campaign poster） |
| 7 | 虚拟试穿（API 参考图） | F20 | ✅ 通过 | `tryon_person.png`、`tryon_garment.png`、`tryon_tryon.png`（同一人像穿上红 T 恤，姿态/背景保持） |
| 8 | PDF 输入 | F22 | ✅ 通过 | `pdf_source.pdf`、`pdf_page_0.png`；1 页 |
| 9 | 文字本地化 / 指定文案 | F10 | ✅ 通过 | `text_composite.png`：PARIS JAZZ 2026 → “巴黎爵士音乐节 2026”完整显示，背景无接缝，颜色/位置保持 |
| 10 | 多轮连续编辑 | F07 | ✅ 通过 | `multiturn_first.png`（红苹果→绿苹果）、`multiturn_second_composite.png`（右上角加金色星星，绿苹果/叶子不变） |

**结论：10/10 官方案例跑通。** Provider 免费档会间歇 429；等额度恢复后重跑即可。文字本地化要求**逐字引用目标文案**，否则模型可能输出乱码。

> 复跑（2026-12-11）：项目为本仓库、权重在 `models/`；10/10 通过。SVG 由官方 `baidu/Unlimited-SVG` Q4_K_M 生成，`engine=unlimited-svg-q4`、warnings=[]；perceive 的 `normals=dsine`；layers 的 `background_inpaint=uniform`（无径向伪影）。text/multiturn 在额度恢复后复跑，均通过。

## 二、关键证据

### 1. 透明贴纸（F01）
- 先用 Provider 生成“带白色描边的云朵贴纸”，再用本地 BiRefNet 抠图。
- 输出 RGBA PNG，alpha 通道极值 0–255；UI 棋盘格预览正常。

### 2. 对象分割（F16）
- GroundingDINO 文本检测 + SAM ViT-B box 提示。
- 检出：`a red apple` box `[293,338,719,772]` score 0.967；`a leaf` box `[519,266,723,402]` score 0.866。
- 输出每个目标的 RGBA cutout、合并 mask、overlay、`detections.json`。

### 3. 图层拆解（F02）
- 照片管线：GroundingDINO + SAM → 对象层；RapidOCR → 文字层；背景补全按场景自动选择 median / 边缘插值 / LaMa。
- 测试海报：背景层 1、对象层 1（a red circle）、文字层 2（PARIS JAZZ 2026 / OCTOBER14-16）。
- 背景补全结果 `background_inpaint=uniform`，纯色底无径向纹理；人像/渐变底走 `edge`，复杂纹理走 LaMa（ONNX CPU）。

### 4. 分层 SVG（F03）
- 同一分层结果组装为 SVG：背景 + 文字为真实可编辑元素；对象层经百度 Unlimited-SVG 纯矢量重绘。
- 使用官方 `baidu/Unlimited-SVG` 的 Q4_K_M GGUF（1.95GB）+ BF16 mmproj（0.87GB），补丁版 `llama-mtmd-cli` 推理。
- 对象层先按 alpha bbox 裁切、2048 灰底输入；模型输出的白色底板被移除，矢量按 `translate/scale` 贴回原 bbox，避免遮住背景层。
- 验证：`engine=unlimited-svg-q4`、warnings=[]；对象层为 `<path>`，文字层 2 个 `<text>`；输出仍保留背景位图层（SVG 内 1 个 `<image>`）。
- `svg_render.png` 为 PyMuPDF 实际渲染结果：红色圆由矢量路径绘制，`OCTOBER 14-16` 为可编辑文字（OCR 已补回词间空格）。
- 局限：Q4 在 CPU 上单个对象约 1.5–3 分钟；复杂照片可能产生较多路径，文件更大。

### 5. 稠密感知（F17）
- 深度：Depth Anything V2 Small，1024×1024。
- 实例：SAM + GroundingDINO 目标框；苹果/叶子两个实例 mask。
- 法线：DSINE v02（官方权重，非商用）在 GPU 上推理，1024 输入约 0.3–1s；输出 `perception.json` 标记 `"normals": "dsine"`。CUDA 不可用或加载失败时才回退深度梯度。

### 6. 多参考图（F08）
- 两张参考图（苹果 + 海报）以 `extra_body.image` 列表发送，Agnes 接受并返回合成海报。
- 验证了 Provider 多参考能力；UI 目前一次只带一张附件，API 已支持多参考。

### 7. 虚拟试穿（F20）
- 先用 Provider 生成人像与服装图，再以两张参考图调用 `/api/v1/tryon`。
- 结果：人物姿态、背景、裤子保持不变，上身换成红色 T 恤；符合“API 参考图 + 本地不重新合成背景”的约定。
- 本地 CatVTON（3.44GB）未集成；当前为 API 模式。

### 8. PDF（F22）
- PyMuPDF 生成 1 页 PDF → 上传 `/api/v1/pdf` → 渲染 `page_0.png`；页数/文本元数据可查。
- 加密 PDF 拒绝、页码范围/旋转的完整 UI 仍待补。

### 9. 文字本地化（F10）
- 用本地蒙版覆盖原 headline 区域，`crop=true` 让 Provider 只处理目标区域，再按蒙版合成。
- 目标文案逐字引用：`巴黎爵士音乐节 2026`；输出完整显示，无右侧裁切。
- `background_match=true` 把 Provider 返回的纯白底平移到海报米白底，消除矩形接缝；蒙版外像素保持 diff=0。

### 10. 多轮连续编辑（F07）
- 第一轮全图蒙版：红苹果 → 绿苹果，形状/高光/阴影/背景保持。
- 第二轮改为右上角小区域蒙版（`crop=true`），在空白处加金色五角星；绿苹果、叶子、背景不被重绘。
- `background_match=true` + 羽化消除白底接缝；结果卡片可继续作为下一轮输入。

## 三、与 SPEC 的实现偏差

| SPEC 选型 | 实际实现 | 原因 |
|---|---|---|
| SAM 2 small/base | SAM ViT-B（点/框提示） | 当前 transformers 4.46 无 `Sam2Model`；SAM1 已满足点选/框选 |
| PaddleOCR | RapidOCR（Apache-2.0 ONNX） | Python 3.12 下 PaddlePaddle 安装风险高；RapidOCR 轻量可用 |
| LaMa 背景补全 | LaMa ONNX + median/edge 快路径 | 已接入；平面/渐变底不必跑模型，复杂纹理才用 LaMa |
| 百度 Unlimited-SVG | 官方 Q4_K_M GGUF + 补丁 llama.cpp | BF16 6.7GB 在 8GB/24GB 上加载抖动；Q4 1.95GB 可稳定运行，输出经裁切/贴回并移除白底 |
| See-through 动漫分层 | 未接入 | 权重/NF4 依赖待 8GB 实机验证 |
| DSINE 法线 | DSINE v02 官方权重 | 已接入；非商用；加载失败回退深度梯度 |
| 本地 CatVTON | API 参考图模式 | 3.44GB 模型与 8GB 显存/依赖待验证 |
| 正式 sessions 持久化 | 对话“继续编辑” | 用户要求单工作台对话式；session 表待补 |

## 四、复现命令

```bash
# 启动工作台
python run.py
# 百度 Unlimited-SVG 快速自检（Q4 CLI，约 1–2 分钟）
python -I scripts/smoke_unlimited_svg.py
# 或逐案例（独立进程，自动释放显存）
python scripts/case_runner.py --case sticker
python scripts/case_runner.py --case segment
python scripts/case_runner.py --case layers
python scripts/case_runner.py --case svg
python scripts/case_runner.py --case perceive
python scripts/case_runner.py --case multiref
python scripts/case_runner.py --case tryon
python scripts/case_runner.py --case pdf
python scripts/case_runner.py --case text
python scripts/case_runner.py --case multiturn
```

最终整轮日志：`data/official/final_all_g.log`（2026-12-11 17:56–18:04，10/10，无重试）。OCR 空格修正后 layers/svg 于 18:10/18:14 单独复跑通过。

## 五、已知问题

1. **Provider 免费档 429**：Agnes 返回“请登录 platform 进行实名认证以获取更高 rpm”；多 Key 轮询能换 Key，但额度耗尽后仍失败。建议实名认证或换付费端点。
2. **中文文字渲染**：Agnes 对“翻译成中文”的指令可能输出乱码；官方提示词指南建议**逐字引用目标文案**，并用高 thinking/更强文字模型。当前 `/edit` 已支持 `action=translate` 与 `action=recolor`，但文字质量取决于 Provider。
3. **背景补全**：海报纯色底走 median、渐变人像走 edge、复杂纹理走 LaMa ONNX；单次 LaMa CPU 约 2–3 秒。极复杂纹理仍可能出现涂抹感。
4. **4GB 档**：尚未实机 gate；BiRefNet 1024 峰值 3.2GB、SAM 1024 峰值 2.7GB，4GB 需 768/512 + tiling。
5. **UI 工具 chips**：图层/SVG/感知已接 API；试穿为“人像+服装”抽屉；PDF/故事板尚未做成 UI 抽屉，API 已可用。
6. **Unlimited-SVG Q4 速度**：CPU（16 线程）单个对象约 1.5–3 分钟，2048 视觉编码占大头；对象层多时线性变慢。当前为 CPU 版 llama.cpp；改 CUDA/Vulkan 版可加速。
7. **DSINE 冷启动**：278MB 权重首次从 G: 冷读可能较慢；`scripts/install_dsine_cache.py` 会镜像到 LOCALAPPDATA，之后约 2–3 秒加载。

## 六、下一步

- 接入 See-through 动漫分层；评估本地 CatVTON。
- 正式 session 持久化/撤销（F07）与 PDF/故事板 UI 抽屉。
- 4GB 实机 gate 与模型 SHA manifest。
- 如额度允许，优先用付费 Provider 复跑文字/多轮案例，减少 429 波动。

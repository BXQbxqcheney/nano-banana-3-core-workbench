# 复杂案例成绩单（对照 Nano Banana 3 公开能力）

> 日期：2026-12-11 ｜ 项目：本仓库 ｜ 权重：`models/`（或 `NB_MODELS_DIR`）
> 说明：没有 Nano Banana 3 API 的直接输出，因此对照的是 Google 公开的官方用例与能力描述（透明、图层拆解、分层 SVG、精准编辑、多参考、法线/深度、试穿等），不是同 prompt 的盲测 A/B。

## 一、复杂案例结果

| # | 案例 | 本地方案 | 结果 | 评分（5 分制） | 证据 |
|---|---|---|---|---|---|
| C1 | 玻璃骑士透明抠图 | BiRefNet General | ✅ 透明边缘、折射保持 | 4.5 | `results/transparent/glass_knight_transparent.png` |
| C2 | 汽水罐透明抠图 | BiRefNet General | ✅ 罐体/水珠完整 | 4.8 | `results/transparent/soda_can_transparent.png` |
| C3 | 篮球包装透明抠图 | BiRefNet General | ✅ 包装盒边缘干净 | 4.8 | `results/transparent/basketball_pack_transparent.png` |
| C4 | 拥挤市集多目标分割 | GroundingDINO + SAM | ⚠️ 苹果/人/招牌好，背包碎片、出租车不完整 | 3.0 | `results/segment_market/overlay.png` |
| C5 | 西部插画分层 | DINO+SAM+OCR+LaMa | ⚠️ 对象层可用，复杂背景补全有残影 | 3.2 | `results/layers2/western/composite.png` |
| C6 | 京都海报分层 | 同上 + 文字层 | ✅ 对象/文字/背景层可用，背景较干净 | 4.0 | `results/layers2/kyoto/composite.png` |
| C7 | 汽水罐两轮编辑 | 蒙版编辑 + Provider | ✅ 深蓝/金配色，精确加入 ZERO SUGAR，罐体/水珠保持 | 4.7 | `results/soda_edit/turn2.png` |
| C8 | 多参考图合成 | Provider 多参考 | ✅ 京都海报 + 汽水罐，文字/风格一致 | 4.6 | `results/multiref/generated.png` |
| C9 | 京都分层 SVG | Unlimited-SVG Q4 + OCR 文字 | ✅ 真实 `<path>` + `<text>`，可编辑 | 4.2 | `results/svg_kyoto/render.png` |
| C10 | 玻璃/汽水/苹果法线 | DSINE v02 | ✅ 曲面、折射、圆柱细节清晰 | 4.7 | `results/normals/*_normals.png` |
| C11 | 动漫角色语义分层 | See-through NF4（512/10，skip depth） | ✅ 技术跑通（24 层，283s）｜⚠️ 8GB/512 质量未达生产级 | 2.5 | `data/see_through_api/composite.png`、`layer_*.png` |

## 二、与 Nano Banana 3 的差距

**已经接近/比肩：**
- 透明抠图（玻璃/水珠/包装）：NB3 官方强调 native alpha；本地方案用 BiRefNet，普通产品图接近。
- 精准区域编辑与多轮一致性：蒙版外逐像素不变；汽水罐两轮编辑保持形状、水珠、背景。
- 多参考图：版式 + 产品合并，风格统一。
- 分层 SVG：对象纯矢量 + 文字 live text；NB3 的字体/曲面排版更强。
- 法线/深度：DSINE 输出细节接近官方 dense perception 的视觉质量。

**仍有明显差距：**
- 拥挤场景分割：GroundingDINO Tiny + SAM ViT-B 对遮挡/小目标弱于 NB3。
- 复杂插画背景补全：LaMa 在人物/马匹大洞上会出现残影；NB3 的生成式补全更强。
- 2K/4K 放大、搜索 grounding、thinking、视频输入未实现（此前范围决定不做）。
- 动漫分层：See-through NF4 已在 8GB 上技术跑通（24 层，约 283s），但 512 分辨率下部分层会错位/幻觉；官方 1280 效果需要 12GB+，当前仅作实验性能力。
- 文字 SVG 的字体粗细/曲线排版是近似，不是 NB3 的 scene-aware text。

## 三、UI 入口

- 工作台：`http://127.0.0.1:8266/`
- 法线画廊 / 2.5D + 自建光源：`http://127.0.0.1:8266/gallery/`
- 历史记录：工作台左栏时钟按钮；SQLite `data/history.db`
- 全部入口：工作台左栏网格按钮；含工作台/新对话/历史/画廊/API/模型/设置/start.cmd
- 一键启动脚本：`http://127.0.0.1:8266/start.cmd`

## 四、复现

```bash
python scripts/build_normal_gallery.py
python run.py
```

> 效果图总览：`data/complex/results/scorecard_contact.png`（复杂案例）与 `data/official/contact_sheet_final.png`（官方 10 例）；See-through 24 层 contact：`data/see_through_out_640/test_image3/contact_layers.png`。

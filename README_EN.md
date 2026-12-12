<div align="center">

# Nano Banana 3 Core Features Workbench (Open Replication)

**Let models other than Nano Banana 3 give creators higher accuracy and consistency throughout iterative image editing — professional-grade results, no compromise.**
— Bai Xiaoqian

[![License: AGPL v3](https://img.shields.io/badge/License-AGPL_v3-blue.svg)](LICENSE)
![Python](https://img.shields.io/badge/Python-3.10--3.12-blue)
![Platform](https://img.shields.io/badge/Platform-Windows%20%7C%20Linux%20%7C%20macOS-lightgrey)
![Tests](https://img.shields.io/badge/pytest-41%20passed-brightgreen)

English ｜ **[中文](README.md)**

A **local-first, single-workbench** open-source image studio: talk to the AI in one conversation while it handles generation, precise masked editing, background removal, layer decomposition, layered SVG, depth/normal perception, virtual try-on, storyboards and PDF references. Generative painting goes to any OpenAI-compatible API; everything that must be **precise** (masks, segmentation, inpainting, compositing, perception) runs on **local open-source models**.

| Workbench | Normal Gallery |
|---|---|
| ![Workbench](docs/images/screenshot_workbench.png) | ![Normal gallery](docs/images/screenshot_gallery.png) |

</div>

---

## Table of contents

- [What it is](#what-it-is)
- [Feature overview](#feature-overview)
- [Quick start](#quick-start)
- [Capabilities, item by item](#capabilities-item-by-item)
  - [1. Transparent cutout](#1-transparent-cutout)
  - [2. Precise masked editing](#2-precise-masked-editing)
  - [3. Multi-turn consistency](#3-multi-turn-consistency)
  - [4. Object segmentation: click + text targets](#4-object-segmentation-click--text-targets)
  - [5. Layer decomposition (photos)](#5-layer-decomposition-photos)
  - [6. Layered SVG](#6-layered-svg)
  - [7. Dense perception: depth / normals / instances](#7-dense-perception-depth--normals--instances)
  - [8. Normal gallery: 2.5D models + free light studio](#8-normal-gallery-25d-models--free-light-studio)
  - [9. Multi-reference composition](#9-multi-reference-composition)
  - [10. Text rendering and replacement](#10-text-rendering-and-replacement)
  - [11. Virtual try-on](#11-virtual-try-on)
  - [12. Anime layer decomposition (experimental)](#12-anime-layer-decomposition-experimental)
  - [13. Storyboard](#13-storyboard)
  - [14. PDF references](#14-pdf-references)
  - [15. History and undo](#15-history-and-undo)
- [The complete same-input comparison](#the-complete-same-input-comparison)
- [Ablation studies (per-component contribution)](#ablation-studies-per-component-contribution)
- [API](#api)
- [Architecture](#architecture)
- [Model weights and licenses](#model-weights-and-licenses)
- [Security](#security)
- [Tests](#tests)
- [Known limitations](#known-limitations)
- [Acknowledgments](#acknowledgments)
- [License](#license)

---

## What it is

- **One workbench, not a pile of tools**: a central chat stream + one composer; ten tools (cutout / masked edit / pick object / layers / anime layers / SVG / PDF / storyboard / perceive / try-on) live as chips or drawers next to the composer. No page switching.
- **The API only paints**: plug in any OpenAI-compatible image endpoint. Multiple keys with Least-Used rotation, 429 cooldown, 401/403 invalidation.
- **Local models stay precise**: BiRefNet matting, SAM click/box prompts, GroundingDINO text targets, Depth Anything depth, DSINE normals, RapidOCR text, LaMa inpainting, Baidu Unlimited-SVG vectorization — pixels outside the mask are always preserved, bit for bit.
- **Non-commercial first**: code is AGPL-3.0-or-later; model weights follow their own licenses, see [NOTICE](NOTICE).

## Feature overview

| Capability | Approach | Status |
|---|---|---|
| Text-to-image / full-image edit | OpenAI-compatible provider, multi-reference | ✅ |
| Precise masked editing | Local brush mask → API edit → local composite; zero diff outside mask | ✅ |
| Click-to-pick objects | SAM ViT-B point prompts | ✅ |
| Text-target segmentation | GroundingDINO Tiny + SAM | ✅ |
| Transparent cutout | BiRefNet General + alpha refinement | ✅ |
| Photo layer decomposition | DINO+SAM+OCR; background median/edge/LaMa inpainting | ✅ |
| Layered SVG | Baidu Unlimited-SVG (Q4 GGUF, runs on 8GB/CPU) + OCR real `<text>` | ✅ |
| Dense perception | Depth Anything V2 Small + DSINE v02 normals + SAM instances | ✅ |
| Multi-reference composition | Provider multi-image | ✅ |
| Virtual try-on | Provider reference mode (person + garment) | ✅ |
| Storyboard | optional text-model planning → per-scene generation + self-contained HTML | ✅ |
| Natural-language task chains | text-model planning → sequential edit / cutout / compose / perceive / gallery steps | ✅ |
| Live workflow graph | task-SSE-driven tree graph with pan / zoom / collapse / HTML export | ✅ |
| PDF references | PyMuPDF render + page text + set as canvas | ✅ |
| History & undo | SQLite persistence, one-click turn undo | ✅ |
| Anime semantic layers | See-through LayerDiff3D NF4 (works on 8GB) | ⚠️ Experimental |

> Official-case reproduction log: [docs/OFFICIAL_CASES.md](docs/OFFICIAL_CASES.md) (**10/10** official cases pass). Complex-case scorecard: [docs/COMPLEX_CASES.md](docs/COMPLEX_CASES.md).

## Quick start

### Requirements

- Python 3.10–3.12
- One OpenAI-compatible image endpoint + API key (any vendor)
- Optional GPU: 8GB verified (RTX 4060 Laptop); CPU works too (SVG vectorization, LaMa and OCR all have CPU paths)
- Disk: ~13GB of local weights under `models/` (point `NB_MODELS_DIR` at any large volume)

### Install

```bash
git clone <your-repo-url>
cd <repo>
pip install -r requirements.txt
```

> For CUDA, install matching torch wheels, e.g.:
> `pip install --index-url https://download.pytorch.org/whl/cu121 torch==2.5.1 torchvision==0.20.1`

### Configure

```bash
cp config.example.yaml config.yaml
```

Edit `config.yaml` with your provider endpoint and key:

```yaml
providers:
  - name: my-provider
    base_url: https://api.example.com/v1
    api_keys: ["sk-..."]          # or key_file: my-keys.txt (gitignored)
    model: your-image-model
    text_model: ""            # optional: text model (storyboard planning); empty = template
    max_concurrency: 20           # hard cap 20
rate_limit:
  max_concurrency: 20             # at most 20 in-flight requests
  batch_size: 20                  # rest once every 20 requests
  cooldown_seconds: 60            # rest for 60 seconds
local:
  models_dir: models              # or NB_MODELS_DIR env var
```

> `config.yaml`, key files, `data/` and `models/` are all in [.gitignore](.gitignore) and never committed.

### Download local weights

```bash
python scripts/download_weights.py --list
python scripts/download_weights.py --all      # ModelScope snapshots + DSINE/LaMa direct links
```

The models root resolves in order: `NB_MODELS_DIR` env var → legacy `G:/modle` if it exists → `<project>/models`. The downloader only writes fixed subdirectories and never builds paths from request data.

| Model | Directory | Purpose |
|---|---|---|
| BiRefNet General | `models/birefnet` | matting / transparent background |
| SAM ViT-B | `models/sam-vit-base` | click / box / instance masks |
| GroundingDINO Tiny | `models/grounding-dino-tiny` | text-target detection |
| Depth Anything V2 Small | `models/depth-anything-v2-small` | depth |
| DSINE v02 | `models/dsine` | surface normals (non-commercial) |
| LaMa ONNX | `models/lama` | complex background/text inpainting (CPU) |
| Unlimited-SVG Q4_K_M | `models/unlimited-svg-q4` | vector object layers (8GB/CPU) |
| Unlimited-SVG BF16 (optional) | `models/unlimited-svg` | official weights for large VRAM |
| See-through NF4 | `models/see-through/...` | anime layers (experimental) |

### Run

```bash
python run.py        # http://127.0.0.1:8266
# Windows one-click: double-click start.cmd
```

The browser completes the session handshake automatically; use the settings modal for base URL / model / text model (storyboard planning, optional) / key / proxy. Two optional installs unlock the heavier pipelines (layered SVG and DSINE normals): patched `llama.cpp` build → `python scripts/install_svg_cli.py`; DSINE weights → `python scripts/convert_dsine.py` → `python scripts/install_dsine_cache.py`. See the docs and script docstrings for details.

## Capabilities, item by item

> Every chapter is a **three-column, same-input / same-prompt comparison**: the left column is the official example's **input** (© Google), the middle column is Google's published **Nano Banana 3 (AA-Image-T2I v2.1 rank #5) output**, and the right column is **this workbench's local output on the same input, using agnes-image-2.1-flash (ranked outside the AA-Image-T2I v2.1 top 87)**. Middle-column material is shown for capability comparison only and remains owned by its author. These are per-capability comparisons, not blind A/B tests.

### 1. Transparent cutout

Same input: the espresso machine from the official "extract a single object" example. NB3 emits a canvas-aligned RGBA natively; this workbench runs **BiRefNet General** matting with alpha refinement — edges, metal reflections and steam survive, directly comparable.

![Transparent cutout comparison](docs/images/compare_transparent.png)

### 2. Precise masked editing

Same input + same mask + same prompt (verbatim from the official docs): swap the cracked blue mug for a terracotta one with a carved leaf pattern. NB3's result and ours are nearly identical; our compositing is done locally with a guaranteed **zero diff outside the mask**, plus feather/erode/color-match/background-match options.

![Masked edit comparison](docs/images/compare_mask_edit.png)

### 3. Multi-turn consistency

Same input, same turn task: translate the official turn-1 English infographic into Spanish while keeping the layout. NB3's official turn 2 completes the translation; our provider call completes the same task — most labels translate correctly with a few flaws (RECIPE CARD stays English, minor typos). That is the instruction-following gap of the provider we ship, see [the complete comparison](#the-complete-same-input-comparison).

![Multi-turn comparison](docs/images/compare_multiturn.png)

### 4. Object segmentation: click + text targets

Same input: the official living-room scene with the same target list (armchair / floor lamp / potted plant). NB3 and this workbench (GroundingDINO Tiny + SAM ViT-B) both emit canvas-aligned RGBA cutouts; all three subjects hit.

![Segmentation comparison](docs/images/compare_segment.png)

### 5. Layer decomposition (photos)

Same input: the official Kyoto poster. NB3 splits four layers; on the **same poster** this workbench produces an inpainted background (the torii gate cleanly rebuilt by LaMa), the cat, the torii gate, lanterns and the KYOTO/JAPAN text layer, plus `layers.json` and a composite check.

![Layer decomposition comparison](docs/images/compare_layers.png)

### 6. Layered SVG

Same input: the source poster from the official SVG chapter (Paris Jazz 2026). Google has not published an SVG output image, so the standard here is **render fidelity against the same source**: Unlimited-SVG Q4 re-vectorizes the objects and OCR restores real `<text>`, and the render lines up with the source block by block.

![Layered SVG comparison](docs/images/compare_svg.png)

### 7. Dense perception: depth / normals / instances

Three same-input rows: ① the cracked portrait → normals: NB3's 3D-relief look and **DSINE v02** agree on structure; ② the bedroom → depth: **Depth Anything V2** separates window/outdoor/indoor like NB3's through-glass depth (different colormap); ③ the corn photo → instances: NB3 masks every kernel while SAM ViT-B only separates cobs and husks — **a real, honestly shown gap**.

![Dense perception comparison](docs/images/compare_perception.png)

### 8. Normal gallery: 2.5D models + free light studio

Unique to this workbench: every perception result becomes an **interactive 2.5D model**. Depth builds a displaced mesh textured with the original image; normals are a toggleable texture. Four directional lights by default — add your own directional/point lights, change color and intensity, click the model to place a light, drag light gizmos around.

![Normal gallery](docs/images/screenshot_gallery.png)

### 9. Multi-reference composition

Same official prompt, same task shape: the official example is **5 person references → "An office group photo of these people, they are making funny faces."** (an office group photo, 5:4). The official five person images are unpublished, so the left column shows **five AI-generated character references** — front-facing studio portraits of different ages, genders and ethnicities (no real-person photos, no back-view crops, so no portrait-rights concerns) — and the right column shows this workbench's office group photo: the official sentence is kept verbatim up front, and in practice constraints for "all five people present (each named by their traits) + a real office scene (cubicles / whiteboard / desks)" are appended so nobody is dropped and the scene holds, with each referenced person's identity preserved in the group. Note: the weather card previously shown here belongs to the official Google Search grounding example — this has been corrected.

**Harder: three heterogeneous references** — the Kyoto scene poster + a person + a red t-shirt, asking him to **wear the referenced shirt inside the referenced poster scene while adopting its illustration style and lighting**. Practical finding: putting the scene reference first anchors the style; face/glasses and the shirt's color and cut all survive. Google publishes no example at this difficulty, so this demonstrates capability beyond the official examples.

![Multi-reference comparison](docs/images/compare_multiref_v3.png)

![Three-reference fusion](docs/images/compare_multiref_hard.png)

### 10. Text rendering and replacement

Same official prompt (the kawaii red-panda sticker, including "the background must be white") straight to text-to-image: NB3's output and ours agree on subject, bamboo hat, leaf, bold outlines and cel-shading.

![Text comparison](docs/images/compare_text.png)

### 11. Virtual try-on

No official try-on example image is published; the right column shows the full chain: person + garment inputs → an output that preserves pose, background and lighting. Local CatVTON is not wired in yet.

![Try-on comparison](docs/images/compare_tryon.png)

### 12. Anime layer decomposition (experimental)

No public NB3 example exists. This workbench integrates **See-through LayerDiff3D NF4** (ModelScope weights, isolated venv, CPU offload); on 8GB VRAM at 640px it extracts 24 semantic layers (hair, eyes, clothing, accessories…). **Quality note**: small layers can misalign or hallucinate; clean 1280px output needs 12GB+, so this stays experimental.

![Anime layers](docs/images/compare_anime.png)

### 13. Storyboard

Same input and same prompt: the official character reference plus the official prompt ("Make a 3 panel comic in a gritty, noir art style…"). NB3 and this workbench both produce three noir panels, and **the same character (white glasses) stays consistent across panels**.

The storyboard drawer: enter one brief, pick 4–12 scenes; **an optional backend text model (Settings → 文本模型, OpenAI-compatible `/chat/completions`) designs the storyboard first** — keeping characters / scenes / style consistent with varied shot language, emitting structured scene JSON; without it, or on failure, the brief falls back to template splitting. Scenes then generate one by one (live progress) → scene grid + one-click "open HTML storyboard" + `storyboard.json` download (tagged `planner: llm:<model> / template`); any scene can be sent back for further editing.

![Storyboard comparison](docs/images/compare_storyboard.png)

![Storyboard drawer](docs/images/screenshot_storyboard_drawer.png)

### 14. PDF references

The PDF drawer: upload a PDF (≤20 pages / 50MB) → page thumbnails → per-page rotation → "set as canvas" sends the page straight into the conversation for editing; page text is previewable.

![PDF drawer](docs/images/screenshot_pdf_drawer.png)

### 15. History and undo

Every turn (user message, attachment, artifacts) is written to local SQLite (`data/history.db`) and restored automatically after refresh or restart. The history panel supports delete, rename and **one-click undo of the last turn** (removes the final user message and everything after it).

![History and undo](docs/images/screenshot_history.png)

## The complete same-input comparison

### Method

- **Same input**: for every non-pure-generation case we crop the **original input** out of Google Cloud's published NB3 example images (espresso scene, living room, Kyoto poster, cracked portrait, bedroom, corn photo, Paris Jazz poster, EN infographic, comic character reference) and re-run it through this workbench's own API / local pipelines.
- **Same prompt**: provider-dependent tasks (mask edit, multi-turn translation, sticker/comic generation) use the **verbatim official prompts**; the mask edit even reuses the official binary mask.
- **No NB3 API anywhere**: the right column comes only from this repository's code + local open weights (BiRefNet / SAM / GroundingDINO / DSINE / Depth Anything / RapidOCR / LaMa / Unlimited-SVG) + your own configured provider.
- The official example images are © Google and shown for capability comparison only; see [NOTICE](NOTICE).

### Master table

| # | Capability | Same input | Nano Banana 3 official output | This workbench | Verdict |
|---|---|---|---|---|---|
| 1 | Transparent cutout | Espresso scene from the official "extract a single object" example | Canvas-aligned RGBA, clean edges | BiRefNet General: metal reflections, steam and portafilter intact, clean edges | ✅ Comparable |
| 2 | Masked edit | Official cracked-mug photo + official binary mask + verbatim prompt | Terracotta mug with carved leaf, lighting matched | Near-identical result; local compositing guarantees **zero diff outside the mask** | ✅ Comparable |
| 3 | Multi-turn (EN→ES) | Official turn-1 EN infographic | Turn 2 fully translated, layout untouched | Most labels translated (LUZ SOLAR / AGUA / HORNEANDO / PLATO TERMINADO / OXÍGENO…); RECIPE CARD untranslated, minor typos | ⚠️ Behind |
| 4 | Object segmentation | Official living room + same target list | 3 canvas-aligned cutouts, very clean edges | GroundingDINO+SAM: 3/3 hit (armchair / floor lamp / monstera), good edges; DINO emits 2 duplicate boxes, aligned by name | ✅ Close |
| 5 | Layer decomposition | Official Kyoto poster | 4 semantic layers (background / midground / foreground / title frame) | LaMa-rebuilt background (torii cleanly removed) + cat + torii + lantern object layers + KYOTO/JAPAN text layers; more layers, weaker semantic grouping | ✅ Close |
| 6 | Layered SVG | Official Paris Jazz source | Official SVG output not published | Unlimited-SVG Q4 vector objects + OCR real `<text>`; render lines up with the source block by block | ✅ Close (by fidelity) |
| 7 | Normals | Official cracked portrait | 3D-relief style normals | DSINE v02: face relief and paper creases match structurally, less saturated colormap | ✅ Comparable |
| 8 | Depth | Official bedroom (river outside) | through-glass / first-surface modes | Depth Anything V2: window / frame / indoor layers match; no through-glass mode, different colormap | ✅ Close |
| 9 | Per-kernel instances | Official corn photo | Independent mask per kernel (hundreds) | SAM ViT-B only separates husks and cob fragments, far behind | ❌ Real gap |
| 10 | Sticker generation | Official prompt (kawaii red panda) | Official sticker output | Same-prompt provider output: subject / hat / leaf / bold outlines / cel-shading agree, style differs | ✅ Comparable |
| 11 | Three-panel comic | Official character reference + official prompt | Three noir panels with speech bubbles and narrative | Three noir panels, **same character consistent across panels**; no speech bubbles, weaker narrative | ✅ Comparable, slightly behind |
| 12 | Multi-reference (5 AI-generated person refs → group photo + 3-reference fusion) | Verbatim official prompt + 5 AI-generated person references; plus a scene+person+garment fusion hard case | Official output: funny office group photo (5:4) | Same-prompt group photo with referenced identities preserved; in the fusion case face/glasses, the red t-shirt, the poster scene and its style all survive | ✅ Comparable, slightly behind (different people); hard case **beyond published official examples** |
| 13 | Virtual try-on | No official example image | — | Full person+garment→output chain, pose/background/lighting preserved | ➖ Not comparable |
| 14 | Anime layers | No official NB3 example | — | See-through NF4 extracts 24 semantic layers (8GB/640) | ⚠️ Experimental |

### Per-case findings

**#1 Transparent cutout (espresso machine)** — input is a crop of the same subject in the official scene. BiRefNet's alpha edges show no fringing on the metal highlights or the steam column; the only difference is canvas convention — the official output is canvas-aligned, and our segmentation tool supports the same alignment (see case #4).

**#2 Masked edit (mug)** — input, mask and prompt are all verbatim from the docs. Both sides swap the blue mug for a matte terracotta one with a leaf pattern under matched lighting; the results are near-identical. The difference is mechanism: our compositing is local and restores original pixels outside the mask (`diff=0`, enforced by a test), with feather / erode / color-match / background-match options.

**#3 Multi-turn EN→ES (infographic)** — same turn task: translate the text only, keep the layout. NB3's official turn 2 completes the translation. Our provider (generations_extra_body edit style) ignored a direct instruction; with a **word-mapping prompt** most labels translate correctly (title, LUZ SOLAR, AGUA, HORNEANDO, PLATO TERMINADO, OXÍGENO, AZÚCAR/ENERGÍA…), leaving RECIPE CARD untranslated and a few typos. Verdict: the architecture supports the task; the gap is the provider's instruction following and improves with a stronger endpoint.

**#4 Object segmentation (living room)** — same scene, same target list. All three subjects hit and are canvas-aligned; edges are not as immaculate as official but production-usable. GroundingDINO returns two duplicate boxes for "floor lamp"; the pipeline aligns outputs by target name (`detections.json` is written for verification).

**#5 Layer decomposition (Kyoto poster)** — the same poster. Official output is four semantic layers; ours yields the inpainted background (torii cleanly removed, stone path intact), the cat, the torii, a lantern object layer and the KYOTO/JAPAN text layers. Our object layers are more numerous and less semantically grouped, and the background shows slight smearing at the sample edges — overall usability is close.

**#6 Layered SVG (Paris Jazz)** — no official SVG output image exists, so the standard is render fidelity against the same source. The Unlimited-SVG Q4 render matches the saxophone, color blocks and moon block by block, and PARIS JAZZ 2026 / EDITION XXVIII come back as real editable `<text>` via OCR.

**#7 Normals (cracked portrait)** — same input. NB3's normals are a high-saturation "3D relief" style; DSINE v02 matches the structure — facial relief, hair curls, paper creases — with a calmer colormap. Normals are geometric data, so matching structure means functional equivalence.

**#8 Depth (bedroom)** — same input. Official offers through-glass and first-surface modes; Depth Anything V2 separates the outdoor far view, window frame and indoor near field the same way, but has no through-glass toggle and uses a different (purple-orange) colormap. Depth exports at 16-bit.

**#9 Per-kernel instances (corn)** — same input, and the largest gap in the whole set: NB3 masks every kernel independently (hundreds), while SAM ViT-B only separates husks and a few cob fragments. This is a model-capability gap, not a pipeline defect, and is shown honestly; dense small-object instance segmentation needs a stronger model.

**#10 Sticker (same-prompt generation)** — verbatim official prompt (including "the background must be white"). Both outputs agree on subject, bamboo hat, leaf, bold outlines, cel-shading and white background; the style difference comes from whichever model your provider hosts — swap endpoints to change styles.

**#11 Three-panel comic (same prompt + same character reference)** — official character reference plus the verbatim prompt (including the original "humurous" typo). Both produce three black-and-white noir panels; ours keeps **the same face / glasses / hairstyle across panels**, but lacks speech bubbles and some of the official's narrative humor. Character consistency is there; caption bubbles depend on the provider.

**#12 Multi-reference (5 AI-generated person refs → group photo + 3-reference fusion)** — official example: 5 person references + the prompt "An office group photo of these people, they are making funny faces." producing an office group photo (5:4). The official person images are unpublished, so pixel-identical input is impossible; we first generate five front-facing studio portraits of different ages, genders and ethnicities with the provider (no real-person photos, no back-view crops), then use them as references with the **same prompt and task shape**, and the referenced identities survive into the group photo. Harder case: fusing the Kyoto scene poster + a person + a red t-shirt — reference order matters a lot (scene first anchors the style), and face/glasses, shirt color/cut, the poster scene and its illustration lighting all survive. Note: the weather card formerly used here is the official Google Search grounding example — corrected.

**#13 try-on / #14 anime layers** — no reusable official inputs; full chains shown. Anime layers are the experimental See-through NF4 integration (24 layers on 8GB/640; clean 1280 needs 12GB+).

### Known gaps

1. **Per-kernel instances**: SAM ViT-B cannot mask individual kernels (#9); needs a stronger segmenter (SAM2 or a dedicated instance model).
2. **Whole-image text rewriting**: multi-turn EN→ES depends on the provider; direct instructions get ignored, word-mapping prompts are needed for stability (#3).
3. **Through-glass depth**: Depth Anything V2 has no first-surface/through-glass toggle (#8).
4. **Large-hole illustration inpainting**: LaMa leaves ghosts on big person/animal holes (complex case C5 = 3.2); NB3 inpaints generatively.
5. **Crowded small targets**: occluded and small objects trail NB3 (complex case C4 = 3.0).
6. **Comic speech bubbles and narrative**: a provider generation boundary (#11).

### Official and complex case scores

- Official cases pass **10/10** (sticker / segment / layers / svg / perceive / multiref / tryon / pdf / text / multiturn), with `engine=unlimited-svg-q4`, `normals=dsine`, `background_inpaint=uniform`; details and logs in [docs/OFFICIAL_CASES.md](docs/OFFICIAL_CASES.md).
- Complex cases C1–C11 (transparent cutouts 4.5–4.8, two-turn edit 4.7, multi-reference 4.6, SVG 4.2, normals 4.7, crowded segmentation 3.0, illustration layers 3.2, anime layers 2.5) in [docs/COMPLEX_CASES.md](docs/COMPLEX_CASES.md).

## Ablation studies (per-component contribution)

The chapter above answers "how close to Nano Banana 3"; this one answers "**is each workbench component worth it**": every ablation toggles or replaces exactly one component with everything else held constant. All numbers come from real runs.

### Ablation table

| # | Component | Conditions | Measured | Verdict |
|---|---|---|---|---|
| A1 | Local mask compositing | Provider output only vs local composite (official mug task, color matching off) | Outside-mask changed pixels: **0.00%** (local) vs **57.7%** (provider only, mean abs diff 37) | Local compositing is the source of the "nothing changes outside the mask" guarantee |
| A2 | Background inpaint tiers | Same Kyoto poster, same object-union hole (24,318 px): none / median / edge / LaMa | Time 0 / 0.01s / 0.01s / 34.9s; in-hole texture std 66.0 / 35.1 / 31.3 | median is fast but flat; edge suits gradients; LaMa is smoothest but ~3500× slower — the automatic variance-based tiering is necessary |
| A3 | DSINE normals | DSINE v02 vs depth-gradient fallback (same portrait) | Mean angular difference 29.7°; <30° for 65.5% of pixels, <15° only 28.9% | The fallback works but loses most curvature detail; DSINE is not optional |
| A4 | Unlimited-SVG vectorization | Bitmap-embedded SVG vs vector objects (same Kyoto poster) | Bitmap arm: **0 `<path>`** (1191KB image); vector arm: **21 real `<path>` + real `<text>`** (1203KB) | Similar file size, but the vector arm's objects are editable and resolution-independent; the bitmap arm is a PNG in an SVG shell |
| A5 | Text-rewrite prompt strategy | reference-mode + direct instruction vs edit + word mapping (same EN→ES) | OCR Spanish labels 1→4, English leftovers 6→1 | Direct instructions get ignored by the provider; word mapping is the necessary strategy today |
| A6 | Multi-reference order | person-first vs scene-first (same 3-reference fusion) | Palette cosine similarity to the scene reference 0.959 → **0.980** | Scene-first anchors the style; ordering is the key free variable |

### Reproduction notes

- A1/A4/A5/A6 go through this repository's REST API (`/api/v1/edit`, `/api/v1/svg`, `/api/v1/generate`); A2/A3 call `app/pipelines` directly (`InpaintBackend` tiers, `PerceptionBackend.normals` vs `_depth_normals`).
- Metrics: A1 per-pixel comparison outside the mask (tol=8 and strict-0 both reported); A2 in-hole Laplacian std (lower = smoother transition); A3 angular distribution between unit normals; A4 `<path>`/`<text>` counts and file size; A5 local RapidOCR label counting; A6 cosine similarity over 4096-bin RGB histograms.
- Same hardware as above (RTX 4060 8GB / CPU LaMa ONNX); numbers are single-run and reproducible in magnitude.

## API

The server is also a local REST API; OpenAPI docs at `http://127.0.0.1:8266/api/docs`.

| Method | Path | Description |
|---|---|---|
| GET | `/api/health` | health + version + provider/model/gate status |
| GET | `/start.cmd` | download the one-click launcher (no auth) |
| GET/POST | `/api/v1/history` | list / create sessions |
| GET/DELETE/PATCH | `/api/v1/history/{id}` | read / delete / rename a session |
| POST | `/api/v1/history/{id}/messages` | append a user/assistant message |
| **POST** | **`/api/v1/history/{id}/undo`** | **undo the last turn (user message + artifacts)** |
| POST | `/api/v1/auth/start` | browser session handshake (no auth) |
| GET/POST | `/api/v1/settings` | read/save config (keys masked) |
| GET | `/api/v1/keys` | key pool status |
| POST | `/api/v1/keys/reset` | clear cooldown/failure flags |
| GET | `/api/v1/models` | model manifest/readiness |
| POST | `/api/v1/generate` | text-to-image / multi-reference |
| POST | `/api/v1/edit` | regional edit (edit/translate/recolor/restyle_text) |
| POST | `/api/v1/transparent` | cutout (multipart or JSON base64) |
| POST | `/api/v1/layers` | photo layer decomposition / anime layers (mode=anime) |
| POST | `/api/v1/svg` | i2svg / t2svg (Unlimited-SVG Q4) |
| POST | `/api/v1/segment` | click (points) or text targets (targets) |
| POST | `/api/v1/perceive` | depth / instances / normals |
| POST | `/api/v1/tryon` | reference-based try-on |
| POST | `/api/v1/storyboard` | brief → per-scene storyboard (optional text-model planning) |
| POST | `/api/v1/pdf` | upload PDF; `GET /api/v1/pdf/{id}/pages[/...]` to read/rotate |
| GET | `/api/v1/tasks/{id}` · `/events` · `/cancel` | task polling / SSE / cancel |
| GET | `/api/v1/files/{task_id}/{name}` | download artifacts |

Task endpoints return `202 {task_id}`; long jobs use SSE or polling; cancellation is supported.

`/api/v1/edit` options: `crop`, `crop_padding`, `feather_px`, `erode_px`, `color_match`, `background_match`. For text replacement or object insertion prefer `crop=true` + `background_match=true`; pixels outside the mask are always restored from the original.

## Architecture

```
static/            single-page workbench (no build step)
static/gallery/    normal/depth 2.5D gallery + light studio (vendored Three.js)
app/
  main.py          FastAPI + auth/CSRF/Origin + static hosting
  auth.py          startup token / session / CSRF (SQLite)
  config.py        YAML config, key masking, hot reload
  keypool.py       Least-Used rotation / 429 cooldown / invalidation
  ratelimit.py     global 20 concurrency + 60s rest every 20 requests
  provider.py      OpenAI-compatible T2I/edit/multi-reference
  tasks.py         tasks/SSE/TTL
  history.py       session persistence + single-turn undo
  model_registry.py / model_paths.py
  pipelines/       matting / segmentation / detection / layers / anime_layers /
                   inpaint / svg_builder / unlimited_svg / perception / ocr / region_edit
scripts/           download_weights / convert_dsine / install_dsine_cache /
                   install_svg_cli / smoke_unlimited_svg / case_runner ...
tests/             41 unit tests (pytest)
docs/              OFFICIAL_CASES / COMPLEX_CASES / SPEC / images
```

## Model weights and licenses

Weights are **not distributed with the repo**; `scripts/download_weights.py` fetches them into fixed directories. Each model follows its own license — summary in [NOTICE](NOTICE): BiRefNet (MIT), SAM (Apache-2.0), GroundingDINO (Apache-2.0), Depth Anything V2 Small (Apache-2.0), DSINE (non-commercial research), LaMa (Apache-2.0 export / Places2 restrictions), RapidOCR (Apache-2.0), Baidu Unlimited-SVG (MIT), llama.cpp (MIT), See-through (non-commercial research), PyMuPDF (AGPL).

## Security

- Keys live only in server-side `config.yaml` / `key_file`; the frontend sees masks; logs are scrubbed.
- Binds `127.0.0.1` by default; startup cookie + session + CSRF + Origin checks.
- Request gate: global concurrency ≤ 20, 60s rest every 20 requests.
- SVG passes whitelist sanitization (no scripts/external refs/event handlers); HTML artifacts are escaped and served inline.
- Download script enforces HTTPS, a host allowlist and redirect validation; model directories are fixed literals, never built from request data.

## Tests

```bash
python -m pytest -q      # 41 passed
```

Plus Playwright browser validation (conversational editing, drawers, gallery light studio, history restore/undo) and an official-case runner (`python scripts/case_runner.py --case <name>`).

## Known limitations

- Free-tier providers can return intermittent 429s; multi-key rotation helps but exhausted quota still fails.
- Chinese in-image text can render incorrectly; quote the exact copy and review manually.
- SAM ViT-B (not SAM2); anime layers are experimental on 8GB; local CatVTON not wired in.
- DSINE/LaMa/See-through are non-commercial/research licenses — swap them out before commercial use.
- Unlimited-SVG Q4 on CPU takes ~1.5–3 minutes per object layer and scales linearly with objects; a CUDA build of llama.cpp is much faster.
- The 4GB tier is unverified (BiRefNet at 1024 peaks at 3.2GB; needs 768/512 + tiling).

## Acknowledgments

- Capability comparisons and example images: Google Nano Banana 3 public documentation and examples (© Google, used for comparison only, all rights reserved by their owner).
- Open models: BiRefNet, SAM, GroundingDINO, Depth Anything V2, DSINE, LaMa, RapidOCR, Baidu Unlimited-SVG, See-through, vtracer, PyMuPDF.
- Reference project: `gpt-image-2.6-复刻` for the UI and open-source delivery format.

## License

Code released under **AGPL-3.0-or-later**, see [LICENSE](LICENSE). Developer: **Bai Xiaoqian**; feedback: **qianxlfk@163.com**.

Version: **0.1.4** (single source of truth: [`app/__init__.py`](app/__init__.py)).

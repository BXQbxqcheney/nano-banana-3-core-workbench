"""Build the normal-map / 2.5D gallery assets.

Runs DSINE through the live workbench for any missing examples, then writes
color/normal/depth PNGs plus items.json under static/gallery/assets/.

Run:
  python scripts/build_normal_gallery.py
"""

from __future__ import annotations

import base64
import io
import json
import time
from pathlib import Path

import httpx
import numpy as np
from PIL import Image

BASE = Path(__file__).resolve().parent.parent
ASSETS = BASE / "static" / "gallery" / "assets"
RAW = BASE / "data" / "gallery" / "raw"
ITEMS = [
    {
        "slug": "apple",
        "title": "红苹果 · 产品级法线",
        "source": "官方 perceive 用例",
        "color": BASE / "data" / "probe" / "probe_0_top_level_b64.png",
        "normal": BASE / "data" / "official" / "perceive_normals.png",
        "depth": BASE / "data" / "official" / "perceive_depth_16bit.png",
    },
    {
        "slug": "glass_knight",
        "title": "玻璃骑士 · 透明与折射",
        "source": "复杂案例 · 玻璃棋子",
        "color": BASE / "data" / "complex" / "glass_knight.png",
        "normal": BASE / "data" / "complex" / "results" / "normals" / "glass_knight_normals.png",
        "depth": BASE / "data" / "complex" / "results" / "normals" / "glass_knight_depth_16bit.png",
    },
    {
        "slug": "soda_can",
        "title": "汽水罐 · 圆柱曲面",
        "source": "复杂案例 · 产品编辑",
        "color": BASE / "data" / "complex" / "soda_can.png",
        "normal": BASE / "data" / "complex" / "results" / "normals" / "soda_can_normals.png",
        "depth": BASE / "data" / "complex" / "results" / "normals" / "soda_can_depth_16bit.png",
    },
    {
        "slug": "basketball_pack",
        "title": "篮球包装 · 平面与印花",
        "source": "复杂案例 · 包装盒",
        "color": BASE / "data" / "complex" / "basketball_pack.png",
        "normal": BASE / "data" / "complex" / "results" / "normals" / "basketball_pack_normals.png",
        "depth": BASE / "data" / "complex" / "results" / "normals" / "basketball_pack_depth_16bit.png",
    },
    {
        "slug": "western_illustration",
        "title": "西部插画 · 多主体场景",
        "source": "复杂案例 · 9 层插画对照",
        "color": BASE / "data" / "complex" / "western_illustration.png",
        "normal": BASE / "data" / "complex" / "results" / "normals" / "western_illustration_normals.png",
        "depth": BASE / "data" / "complex" / "results" / "normals" / "western_illustration_depth_16bit.png",
    },
    {
        "slug": "kyoto_poster",
        "title": "京都海报 · 分层图形",
        "source": "复杂案例 · 3–6 层海报",
        "color": BASE / "data" / "complex" / "kyoto_poster.png",
        "normal": BASE / "data" / "complex" / "results" / "normals" / "kyoto_poster_normals.png",
        "depth": BASE / "data" / "complex" / "results" / "normals" / "kyoto_poster_depth_16bit.png",
    },
    {
        "slug": "crowded_market",
        "title": "市集 · 拥挤场景",
        "source": "复杂案例 · 多目标分割",
        "color": BASE / "data" / "complex" / "crowded_market.png",
        "normal": BASE / "data" / "complex" / "results" / "normals" / "crowded_market_normals.png",
        "depth": BASE / "data" / "complex" / "results" / "normals" / "crowded_market_depth_16bit.png",
    },
    {
        "slug": "cloud_sticker",
        "title": "云朵贴纸 · 扁平插画",
        "source": "官方 sticker 用例",
        "color": BASE / "data" / "official" / "sticker_source.png",
    },
]


def _run_perceive(client: httpx.Client, csrf: str, image_bytes: bytes, out_dir: Path) -> dict:
    response = client.post(
        "/api/v1/perceive",
        json={"image_base64": base64.b64encode(image_bytes).decode(), "tasks": ["depth", "normals"]},
        headers={"X-CSRF-Token": csrf},
    )
    if response.status_code != 202:
        raise RuntimeError(f"perceive submit {response.status_code}: {response.text[:200]}")
    task_id = response.json()["task_id"]
    for _ in range(300):
        task = client.get(f"/api/v1/tasks/{task_id}").json()
        if task.get("status") in ("done", "failed"):
            break
        time.sleep(1)
    if task.get("status") != "done":
        raise RuntimeError(f"perceive failed: {task.get('error')}")
    out_dir.mkdir(parents=True, exist_ok=True)
    for output in task.get("outputs", []):
        (out_dir / output["name"]).write_bytes(client.get(output["url"]).content)
    return client.get(f"/api/v1/files/{task_id}/perception.json").json()


def _fit(image: Image.Image, max_side: int = 768) -> Image.Image:
    if max(image.size) <= max_side:
        return image
    scale = max_side / max(image.size)
    return image.resize(
        (max(1, int(image.width * scale)), max(1, int(image.height * scale))),
        Image.Resampling.LANCZOS,
    )


def _depth8(path: Path) -> Image.Image:
    image = Image.open(path)
    array = np.array(image)
    if array.dtype == np.uint16:
        array = (array / 257.0).clip(0, 255).astype(np.uint8)
    else:
        array = array.astype(np.uint8)
    return Image.fromarray(array, "L")


def main() -> int:
    ASSETS.mkdir(parents=True, exist_ok=True)
    RAW.mkdir(parents=True, exist_ok=True)
    manifest: list[dict] = []
    with httpx.Client(base_url="http://127.0.0.1:8266", timeout=180) as client:
        client.get("/")
        csrf = client.post("/api/v1/auth/start").json()["csrf_token"]
        for item in ITEMS:
            slug = item["slug"]
            color_path = item["color"]
            normal_path = item.get("normal")
            depth_path = item.get("depth")
            if not normal_path or not Path(normal_path).is_file():
                raw_dir = RAW / slug
                image_bytes = color_path.read_bytes()
                meta = _run_perceive(client, csrf, image_bytes, raw_dir)
                normal_path = raw_dir / "normals.png"
                depth_path = raw_dir / "depth_16bit.png"
                item["normals_method"] = meta.get("normals", "dsine")
            if not normal_path or not Path(normal_path).is_file() or not depth_path or not Path(depth_path).is_file():
                print("skip", slug, "missing normals/depth")
                continue
            color = _fit(Image.open(color_path).convert("RGB"))
            normal = _fit(Image.open(normal_path).convert("RGB"), max_side=768)
            depth = _fit(_depth8(Path(depth_path)).convert("L"), max_side=768)
            target = ASSETS / slug
            target.mkdir(parents=True, exist_ok=True)
            color.save(target / "color.png")
            normal.save(target / "normal.png")
            depth.save(target / "depth.png")
            manifest.append(
                {
                    "slug": slug,
                    "title": item["title"],
                    "source": item["source"],
                    "width": color.width,
                    "height": color.height,
                    "normals": item.get("normals_method", "dsine"),
                    "depth_scale": 0.5,
                }
            )
            print("saved", slug, color.size)
    (ASSETS.parent / "items.json").write_text(
        json.dumps({"items": manifest}, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print("items", len(manifest))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

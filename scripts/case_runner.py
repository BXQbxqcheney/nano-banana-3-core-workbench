"""Run one official-style Nano Banana 3 case against the local workbench.

Usage:
  python scripts/case_runner.py --case sticker
Cases: sticker | segment | layers | svg | perceive | multiref | tryon | text | multiturn | pdf

Each invocation starts a fresh app so heavy local models are released between
cases (the RTX 4060 8GB target cannot hold BiRefNet + SAM + DINO simultaneously).
"""

from __future__ import annotations

import argparse
import base64
import io
import json
import sys
import time
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.main import create_app

OUT = Path("data/official")
APPLE = Path("data/probe/probe_0_top_level_b64.png")
POSTER = Path("data/poster_test.png")
CASES = {"sticker", "segment", "layers", "svg", "perceive", "multiref", "tryon", "text", "multiturn", "pdf"}


def b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def save(name: str, data: bytes) -> Path:
    OUT.mkdir(parents=True, exist_ok=True)
    path = Path(OUT, name)
    path.write_bytes(data)
    return path


def poll(client: TestClient, task_id: str, timeout: int = 420) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        task = client.get(f"/api/v1/tasks/{task_id}").json()
        if task.get("status") in ("done", "failed", "cancelled"):
            return task
        time.sleep(1)
    return {"status": "timeout", "error": {"message": "client timeout"}}


def download_outputs(client: TestClient, task: dict, prefix: str) -> list[str]:
    saved: list[str] = []
    for output in task.get("outputs", []):
        response = client.get(output["url"])
        if response.status_code == 200:
            name = f"{prefix}_{output['name']}"
            saved.append(str(save(name, response.content)))
    return saved


def post_task(client: TestClient, path: str, payload: dict, csrf: str) -> dict:
    response = client.post(path, json=payload, headers={"X-CSRF-Token": csrf})
    data = response.json()
    if response.status_code not in (200, 201, 202):
        raise RuntimeError(f"{path} -> {response.status_code}: {data}")
    return data


def full_mask(image: Image.Image) -> str:
    mask = Image.new("L", image.size, 255)
    buffer = io.BytesIO()
    mask.save(buffer, "PNG")
    return b64(buffer.getvalue())


def region_mask(image: Image.Image, box: tuple[int, int, int, int]) -> str:
    mask = Image.new("L", image.size, 0)
    ImageDraw.Draw(mask).rectangle(box, fill=255)
    buffer = io.BytesIO()
    mask.save(buffer, "PNG")
    return b64(buffer.getvalue())


def run_case(case: str) -> dict:
    app = create_app()
    result: dict = {"case": case, "ok": False, "files": [], "notes": []}
    with TestClient(app) as client:
        client.get("/")
        start = client.post("/api/v1/auth/start")
        csrf = start.json()["csrf_token"]
        headers = {"X-CSRF-Token": csrf}

        if case == "sticker":
            gen = post_task(
                client,
                "/api/v1/generate",
                {"prompt": "A die-cut sticker of a smiling cloud, thick even white border, flat vector style, isolated on a plain light background, no shadow", "size": "1024x1024"},
                csrf,
            )
            task = poll(client, gen["task_id"])
            if task["status"] != "done":
                raise RuntimeError(task.get("error"))
            image_bytes = client.get(task["outputs"][0]["url"]).content
            result["files"].append(str(save("sticker_source.png", image_bytes)))
            response = client.post(
                "/api/v1/transparent",
                files={"file": ("source.png", image_bytes, "image/png")},
                data={"mode": "cutout"},
                headers=headers,
            )
            task = poll(client, response.json()["task_id"])
            if task["status"] != "done":
                raise RuntimeError(task.get("error"))
            transparent = client.get(task["outputs"][0]["url"]).content
            result["files"].append(str(save("sticker_transparent.png", transparent)))
            alpha = Image.open(io.BytesIO(transparent)).getchannel("A")
            result["notes"].append(f"alpha extrema={alpha.getextrema()}")
            result["ok"] = True

        elif case == "segment":
            image = APPLE.read_bytes()
            data = post_task(client, "/api/v1/segment", {"image_base64": b64(image), "targets": ["a red apple", "a leaf"]}, csrf)
            task = poll(client, data["task_id"])
            if task["status"] != "done":
                raise RuntimeError(task.get("error"))
            result["files"] = download_outputs(client, task, "segment")
            result["notes"].append([item.get("label") for item in task.get("outputs", []) if item.get("label")])
            result["ok"] = True

        elif case == "layers":
            image = POSTER.read_bytes()
            data = post_task(client, "/api/v1/layers", {"image_base64": b64(image), "objects": ["a red circle"], "text_layers": True}, csrf)
            task = poll(client, data["task_id"])
            if task["status"] != "done":
                raise RuntimeError(task.get("error"))
            result["files"] = download_outputs(client, task, "layers")
            result["notes"].append([item.get("label") for item in task.get("outputs", []) if item.get("label")])
            result["ok"] = True

        elif case == "svg":
            image = POSTER.read_bytes()
            data = post_task(
                client,
                "/api/v1/svg",
                {
                    "mode": "i2svg",
                    "image_base64": b64(image),
                    "objects": ["a red circle"],
                    "text_layers": True,
                    "use_unlimited_svg": True,
                },
                csrf,
            )
            task = poll(client, data["task_id"], timeout=1800)
            if task["status"] != "done":
                raise RuntimeError(task.get("error"))
            result["files"] = download_outputs(client, task, "svg")
            svg = client.get([o for o in task["outputs"] if o["name"] == "layered.svg"][0]["url"]).text
            layers_meta = client.get([o for o in task["outputs"] if o["name"] == "layers.json"][0]["url"]).json().get("meta", {})
            result["notes"].append(f"text_elements={svg.count('<text')} groups={svg.count('<g ')}")
            result["notes"].append(f"engine={layers_meta.get('svg_engine')} warnings={layers_meta.get('warnings')}")
            result["ok"] = True

        elif case == "perceive":
            image = APPLE.read_bytes()
            data = post_task(
                client,
                "/api/v1/perceive",
                {"image_base64": b64(image), "tasks": ["depth", "normals", "instances"], "targets": ["a red apple", "a leaf"]},
                csrf,
            )
            task = poll(client, data["task_id"])
            if task["status"] != "done":
                raise RuntimeError(task.get("error"))
            result["files"] = download_outputs(client, task, "perceive")
            result["ok"] = True

        elif case == "multiref":
            refs = [b64(APPLE.read_bytes()), b64(POSTER.read_bytes())]
            data = post_task(
                client,
                "/api/v1/generate",
                {"prompt": "Combine the apple product and the poster layout into one cohesive campaign poster, keep both subjects recognizable", "references": refs, "size": "1024x1024"},
                csrf,
            )
            task = poll(client, data["task_id"])
            if task["status"] != "done":
                raise RuntimeError(task.get("error"))
            result["files"] = download_outputs(client, task, "multiref")
            result["ok"] = True

        elif case == "tryon":
            person = post_task(client, "/api/v1/generate", {"prompt": "Full body studio photo of a person standing straight, neutral pose, plain light background, photorealistic", "size": "1024x1024"}, csrf)
            person_task = poll(client, person["task_id"])
            garment = post_task(client, "/api/v1/generate", {"prompt": "A red short-sleeve t-shirt product photo on a plain white background, front view, no model", "size": "1024x1024"}, csrf)
            garment_task = poll(client, garment["task_id"])
            if person_task["status"] != "done" or garment_task["status"] != "done":
                raise RuntimeError("person/garment generation failed")
            person_bytes = client.get(person_task["outputs"][0]["url"]).content
            garment_bytes = client.get(garment_task["outputs"][0]["url"]).content
            result["files"].append(str(save("tryon_person.png", person_bytes)))
            result["files"].append(str(save("tryon_garment.png", garment_bytes)))
            data = post_task(
                client,
                "/api/v1/tryon",
                {"person_base64": b64(person_bytes), "garment_base64": b64(garment_bytes), "mode": "api"},
                csrf,
            )
            task = poll(client, data["task_id"])
            if task["status"] != "done":
                raise RuntimeError(task.get("error"))
            result["files"] += download_outputs(client, task, "tryon")
            result["ok"] = True

        elif case == "text":
            image = Image.open(POSTER).convert("RGB")
            mask = Image.new("L", image.size, 0)
            draw = ImageDraw.Draw(mask)
            draw.rectangle((60, 80, 980, 180), fill=255)
            mask_buffer = io.BytesIO()
            mask.save(mask_buffer, "PNG")
            data = post_task(
                client,
                "/api/v1/edit",
                {
                    "image_base64": b64(POSTER.read_bytes()),
                    "mask_base64": b64(mask_buffer.getvalue()),
                    "prompt": 'Replace the masked headline with exactly "巴黎爵士音乐节 2026". Keep the same font weight, color, size, position and background.',
                    "action": "edit",
                    "options": {"crop": True, "feather_px": 2, "erode_px": 2, "background_match": True},
                },
                csrf,
            )
            task = poll(client, data["task_id"])
            if task["status"] != "done":
                raise RuntimeError(task.get("error"))
            result["files"] = download_outputs(client, task, "text")
            result["ok"] = True

        elif case == "multiturn":
            image = Image.open(APPLE).convert("RGB")
            first = post_task(
                client,
                "/api/v1/edit",
                {
                    "image_base64": b64(APPLE.read_bytes()),
                    "mask_base64": full_mask(image),
                    "prompt": "Make the apple green, keep shape, lighting, shadow and white background.",
                    "options": {"feather_px": 0, "erode_px": 0},
                },
                csrf,
            )
            first_task = poll(client, first["task_id"])
            if first_task["status"] != "done":
                raise RuntimeError(first_task.get("error"))
            composite = client.get([o for o in first_task["outputs"] if o["name"] == "composite.png"][0]["url"]).content
            result["files"].append(str(save("multiturn_first.png", composite)))
            base = Image.open(io.BytesIO(composite)).convert("RGB")
            second = post_task(
                client,
                "/api/v1/edit",
                {
                    "image_base64": b64(composite),
                    "mask_base64": region_mask(base, (850, 30, 1010, 190)),
                    "prompt": "This crop is a plain white area. Draw one small gold five-pointed star sticker in the center. Keep everything else unchanged.",
                    "options": {"crop": True, "feather_px": 6, "erode_px": 0, "background_match": True},
                },
                csrf,
            )
            second_task = poll(client, second["task_id"])
            if second_task["status"] != "done":
                raise RuntimeError(second_task.get("error"))
            result["files"] += download_outputs(client, second_task, "multiturn_second")
            result["ok"] = True

        elif case == "pdf":
            import fitz

            doc = fitz.open()
            page = doc.new_page(width=1024, height=1024)
            page.insert_image(fitz.Rect(0, 0, 1024, 1024), filename=str(POSTER))
            pdf_bytes = doc.tobytes()
            doc.close()
            response = client.post(
                "/api/v1/pdf",
                files={"file": ("poster.pdf", pdf_bytes, "application/pdf")},
                headers=headers,
            )
            if response.status_code not in (200, 201):
                raise RuntimeError(response.text)
            result["files"].append(str(save("pdf_source.pdf", pdf_bytes)))
            meta = client.get("/api/v1/pdf/current/pages").json()
            result["notes"].append(f"pages={meta.get('page_count')}")
            page_image = client.get("/api/v1/pdf/current/pages/0/image")
            result["files"].append(str(save("pdf_page_0.png", page_image.content)))
            result["ok"] = True

    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--case", required=True, choices=sorted(CASES))
    args = parser.parse_args()
    try:
        result = run_case(args.case)
    except Exception as exc:  # noqa: BLE001
        result = {"case": args.case, "ok": False, "error": f"{type(exc).__name__}: {exc}", "files": []}
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())

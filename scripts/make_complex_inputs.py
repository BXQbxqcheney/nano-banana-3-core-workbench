"""Generate a small set of complex benchmark inputs through the local Provider.

Run with the workbench up:
  python scripts/make_complex_inputs.py
Outputs: data/complex/*.png
"""

from __future__ import annotations

import time
from pathlib import Path

import httpx

OUT = Path("data/complex")
PROMPTS = {
    "western_illustration": "A wide western-style flat illustration: a cowboy on horseback in a desert, wildflowers, a detailed saddle, distant ridges, big sky, clean vector-like shapes, no text, 1:1 composition",
    "kyoto_poster": "A Kyoto sakura travel poster, layered flat illustration: stone path, sakura trees, torii gate, distant mountains, large headline 'KYOTO 2027', clean shapes, warm spring palette",
    "glass_knight": "A transparent glass chess knight on a dark reflective surface, dramatic studio lighting, refractions and caustics, high detail, product photography",
    "soda_can": "A curved aluminum soda can with a colorful label, water droplets, studio product shot, plain light background, front view",
    "basketball_pack": "A basketball product package box with bold sports graphics, studio product photo, plain light background, front view",
    "crowded_market": "A crowded street market with five clearly visible objects: a red apple, a blue backpack, a yellow taxi, a green sign, a person in a white hat; photorealistic, daylight",
}


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    with httpx.Client(base_url="http://127.0.0.1:8266", timeout=180) as client:
        client.get("/")
        csrf = client.post("/api/v1/auth/start").json()["csrf_token"]
        for name, prompt in PROMPTS.items():
            for attempt in range(3):
                response = client.post(
                    "/api/v1/generate",
                    json={"prompt": prompt, "size": "1024x1024"},
                    headers={"X-CSRF-Token": csrf},
                )
                if response.status_code not in (200, 201, 202):
                    print(name, "submit", response.status_code, response.text[:160])
                    time.sleep(70)
                    continue
                task_id = response.json()["task_id"]
                task = {}
                for _ in range(300):
                    task = client.get(f"/api/v1/tasks/{task_id}").json()
                    if task.get("status") in ("done", "failed"):
                        break
                    time.sleep(1)
                if task.get("status") == "done" and task.get("outputs"):
                    data = client.get(task["outputs"][0]["url"]).content
                    (OUT / f"{name}.png").write_bytes(data)
                    print(name, "saved", len(data))
                    break
                print(name, "task", task.get("status"), str(task.get("error"))[:160])
                time.sleep(70)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

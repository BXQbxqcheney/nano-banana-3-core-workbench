"""Tests for the LLM storyboard scene-plan parser."""

from __future__ import annotations

from app.api.routes import parse_scene_plan

PLAN = """```json
[
  {"text": "远景：雨夜便利店", "prompt": "Wide shot of a convenience store on a rainy night, neon lights", "aspect_ratio": "16:9"},
  {"text": "特写：橘猫", "prompt": "Close-up of an orange tabby cat waiting under the eaves", "aspect_ratio": "16:9"}
]
```"""


def test_parse_scene_plan_accepts_fenced_json() -> None:
    scenes = parse_scene_plan(PLAN, 6)
    assert len(scenes) == 2
    assert scenes[0]["text"] == "远景：雨夜便利店"
    assert scenes[1]["prompt"].startswith("Close-up")


def test_parse_scene_plan_extracts_bare_array_and_fills_text() -> None:
    raw = '前置说明 [ {"prompt": "panel one"}, {"prompt": "panel two"}, {"prompt": "panel three"} ] 后置说明'
    scenes = parse_scene_plan(raw, 6)
    assert [scene["text"] for scene in scenes] == ["Scene 1", "Scene 2", "Scene 3"]
    assert all(scene["aspect_ratio"] == "16:9" for scene in scenes)


def test_parse_scene_plan_clamps_to_count_and_drops_empty() -> None:
    raw = """[
      {"text": "a", "prompt": "p1"},
      {"text": "b", "prompt": ""},
      {"text": "c", "prompt": "p3"},
      {"text": "d", "prompt": "p4"},
      {"text": "e", "prompt": "p5"},
      {"text": "f", "prompt": "p6"}
    ]"""
    scenes = parse_scene_plan(raw, 4)
    assert len(scenes) == 4
    assert scenes[1]["prompt"] == "p3"


def test_parse_scene_plan_returns_empty_on_garbage() -> None:
    assert parse_scene_plan("", 6) == []
    assert parse_scene_plan("不是 JSON 的回复", 6) == []
    assert parse_scene_plan('{"text": "不是数组"}', 6) == []

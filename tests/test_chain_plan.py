"""Tests for the natural-language chain plan parser."""

from __future__ import annotations

from app.pipelines.chain import parse_plan

PLAN = """```json
[
  {"action": "provider_edit", "label": "改成红色毛衣", "prompt": "把衣服改成红色毛衣", "image": "input1"},
  {"action": "cutout", "label": "抠出人像", "image": "prev"},
  {"action": "compose", "label": "放到图2背景", "foreground": "prev", "background": "input2"},
  {"action": "gallery_2_5d", "label": "加入法线画廊", "image": "prev"}
]
```"""


def test_parse_plan_accepts_fenced_mixed_steps() -> None:
    plan = parse_plan(PLAN, 2)
    assert len(plan) == 4
    assert plan[0]["action"] == "provider_edit"
    assert plan[0]["prompt"] == "把衣服改成红色毛衣"
    assert plan[1]["image"] == "prev"
    assert plan[2]["foreground"] == "prev"
    assert plan[2]["background"] == "input2"
    assert plan[3]["action"] == "gallery_2_5d"


def test_parse_plan_drops_unknown_actions_and_bad_items() -> None:
    raw = """[
      {"action": "make_video", "label": "不支持的步骤"},
      {"text": "纯文本元素"},
      {"action": "perceive", "image": "prev"}
    ]"""
    plan = parse_plan(raw, 1)
    assert [step["action"] for step in plan] == ["perceive"]


def test_parse_plan_clamps_to_eight_steps() -> None:
    raw = "[" + ",".join('{"action": "cutout", "image": "input1"}' for _ in range(12)) + "]"
    plan = parse_plan(raw, 1)
    assert len(plan) == 8


def test_parse_plan_returns_empty_on_garbage() -> None:
    assert parse_plan("", 1) == []
    assert parse_plan("帮我处理图片", 1) == []
    assert parse_plan('{"action": "cutout"}', 1) == []

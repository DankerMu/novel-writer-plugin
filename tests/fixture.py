"""Build a small, hand-written demo novel project for tests and smoke runs.

This is fixture content: an invented premise just rich enough for the pipeline
(outline, chapter contracts, world rules, two characters, style profile). Run
`python3 tests/fixture.py <dir>` to create it on disk.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

VOLUME = 1
TOTAL_CHAPTERS = 12

BRIEF = """# 夜班便利店

## 基本信息

- **书名**：夜班便利店
- **题材**：都市异闻
- **目标卷数**：1 卷
- **每卷章数**：12

## 核心设定

### 世界观一句话

凌晨两点以后，街角那家便利店接待的客人不全是人，而店员只要守住店规就能平安下班。

### 核心冲突

许知夏只想攒够学费，却发现上一任夜班店员不是辞职，是被记在了账上。

### 主角概念

- **姓名**：许知夏
- **身份**：复读一年的准大学生，便利店夜班收银员
- **目标**：干满三个月，拿到学费
- **内在矛盾**：怕麻烦，但见不得别人被坑

## 风格定位

- **基调**：轻松带刺，偶尔发冷
- **节奏**：单元事件推进，每章一个客人
- **风格样本来源**：template

## 读者画像

- **目标平台**：general
"""

RULES = {"rules": [
    {"id": "W-001", "category": "store_rule", "constraint_type": "hard", "canon_status": "established",
     "rule": "凌晨两点以后进店的客人，店员不能问对方的名字"},
    {"id": "W-002", "category": "store_rule", "constraint_type": "hard", "canon_status": "established",
     "rule": "店里的商品必须按标价收钱，不能赠送，也不能多收"},
    {"id": "W-003", "category": "store_rule", "constraint_type": "hard", "canon_status": "planned",
     "rule": "客人赊的账会记在当班店员的影子上，影子越淡，人越不被别人看见"},
]}

CHARACTERS = {
    "xu-zhixia": {
        "display_name": "许知夏", "role": "protagonist",
        "core_drive": "攒够学费离开这座小城",
        "speech_pattern": "嘴上嫌麻烦，句子短，爱用反问",
        "abilities": [{"name": "记账极快", "canon_status": "established"}],
        "known_facts": [{"fact": "上一任夜班店员的去向", "canon_status": "planned"}],
        "relationships": [{"target": "老周", "status": "雇佣，互相试探", "canon_status": "established"}],
    },
    "lao-zhou": {
        "display_name": "老周", "role": "mentor",
        "core_drive": "让这家店继续开下去",
        "speech_pattern": "慢吞吞，爱说半句话，从不解释店规的来历",
        "abilities": [], "known_facts": [],
        "relationships": [{"target": "许知夏", "status": "雇主", "canon_status": "established"}],
    },
}

STYLE_SAMPLES = """# 风格样本

## 动作

许知夏把扫码枪往柜台上一磕，塑料壳发出一声不太情愿的脆响。货架尽头那桶泡面还在往下滴水，
她盯了三秒，决定当没看见。

## 对话

「几点了？」
「两点零七。」老周头也没抬，「你表快了。」
「我没戴表。」
「那就是你快了。」

## 语域微注入

冷柜的灯闪了两下，店里所有的影子一起往门口偏了偏。许知夏把这一幕认真记在心里，
然后认真地想：夜班补贴是不是给少了。
"""

EVENTS = [
    "许知夏第一次独自值夜班。凌晨两点后来了一位浑身湿透的客人，要买一把店里没有标价的旧伞，她差点开口问对方名字。",
    "湿透的客人第二晚又来，想用一枚不属于任何年份的硬币付账。许知夏按标价拒收，客人留下一句没头没尾的道谢。",
    "许知夏在交班本最后一页发现上一任店员的字迹，记录停在一笔没有结清的赊账上。老周合上本子，只说了半句话。",
]


def chapter_title(c: int) -> str:
    return ["第一个夜班", "不找零的硬币", "交班本最后一页"][c - 1] if c <= 3 else f"第{c}位客人"


def outline() -> str:
    parts = ["# 第 1 卷大纲：三个月试用期\n"]
    for c in range(1, TOTAL_CHAPTERS + 1):
        event = EVENTS[c - 1] if c <= 3 else f"第 {c} 位深夜客人带来一件新的麻烦，许知夏靠店规和算账化解。"
        parts.append(f"""### 第 {c} 章: {chapter_title(c)}

- **Storyline**: main-arc
- **POV**: 许知夏
- **Location**: 街角便利店
- **Conflict**: {event}
- **Arc**: 试用期第 {c} 夜
- **Foreshadowing**: {"F-001 埋设" if c == 1 else "F-001 推进" if c == 3 else "无"}
- **StateChanges**: 许知夏对店规的理解加深一层
- **TransitionHint**: 无
- **Phase**: {"期待" if c <= 4 else "试探"}
""")
    return "\n".join(parts)


def contract(c: int) -> str:
    event = EVENTS[c - 1] if c <= 3 else f"第 {c} 位深夜客人带来一件新的麻烦，许知夏靠店规和算账化解。"
    foreshadow = "- F-001：湿透的客人看了一眼收银台下的交班本" if c in (1, 3) else "- 无"
    return f"""## 第 {c} 章：{chapter_title(c)}

### 基本信息
- **章号**：{c}
- **故事线**：main-arc
- **POV**：许知夏
- **场景**：街角便利店，凌晨

### 事件（本章发生了什么）
{event}

### 互动设计
- **场景1**：交班（600字）
  - 参与者：许知夏、老周
  - 动态：老周交代店规却不解释来历，许知夏嘴上应付、心里记账
  - 信息传递：两条店规通过老周的叮嘱和许知夏的反问带出
- **场景2**：深夜客人（1800字）
  - 参与者：许知夏、客人
  - 动态：客人试探店员会不会破规矩，许知夏在怕麻烦和守规矩之间摇摆
  - 信息传递：客人不是普通人，通过细节而不是旁白让读者察觉

### 质感锚点
- 收银台边缘缠着透明胶的计算器（上一任店员留下的，按键 7 不灵）
- 门口那只永远在滴水的伞桶（没有人见过谁往里放伞）

### 声音节拍
- 交班时：嫌麻烦的轻松吐槽
- 客人进门时：一句冷下来的短句
- 章末：回到算账式的自嘲

### 冲突与抉择
- **冲突**：守店规还是图省事
- **抉择**：照规矩拒绝客人，或者破例一次早点打发走
- **赌注**：破规矩的代价没人说清，这本身就是威胁

### 局势变化（章首 → 章末）
| 维度 | 章首 | 章末 |
|------|------|------|
| 外部威胁 | 未知 | 客人记住了她 |
| 主角处境 | 以为只是普通夜班 | 知道店规不是摆设 |
| 关键关系 | 老周是普通店长 | 老周知道得比说的多 |

### 钩子
- **章末悬念**：客人离开后，伞桶里多了一把没人放进去的伞
- **类型**：cliffhanger

### 事件中自然流露的角色特质
- 许知夏：面对客人的试探时先算账再开口，流露出怕麻烦却守底线
- 老周：交代店规时只说半句，流露出知情不报

### 事件中自然推进的伏笔
{foreshadow}

### 世界规则约束
- W-001：客人进店是两点以后，许知夏不能问名字
- W-002：旧伞没有标价，不能送

### 前章衔接
- {"无（开篇章）" if c == 1 else f"来自第 {c - 1} 章：客人留下的悬念"}

### 验收标准
1. 核心事件在正文中完整呈现
2. 许知夏的抉择有明确因果
3. 章末局势与章首有可辨识的不可逆变化
4. 钩子能让读者想翻下一章
5. 两条店规都通过角色行为带出，没有旁白说明
"""


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _write_json(path: Path, data) -> None:
    _write(path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def sample_chapter(c: int, paragraphs: int = 40) -> str:
    """Filler prose that passes the format lint (corner-bracket quotes, no dashes)."""
    body = [f"# 第 {c} 章 {chapter_title(c)}", ""]
    for i in range(paragraphs):
        if i % 4 == 3:
            body.append(f"「第 {i + 1} 笔账我记下了。」许知夏把计算器往里推了推，没有抬头。")
        else:
            body.append(f"冷柜的灯闪了一下，许知夏数到第 {i + 1} 件货，把标价签重新贴正，顺手擦掉柜台上那圈水渍。")
        body.append("")
    return "\n".join(body)


def build_project(root: Path, chapters_done: int = 0, state: str = "WRITING") -> Path:
    """Create the demo project with `chapters_done` chapters already committed."""
    root = Path(root)
    for d in ("chapters", "summaries", "evaluations", "logs", "state", "foreshadowing",
              "storylines/main-arc", "characters/active", "world",
              f"volumes/vol-{VOLUME:02d}/chapter-contracts", "staging"):
        (root / d).mkdir(parents=True, exist_ok=True)
    _write(root / "brief.md", BRIEF)
    _write(root / "style-samples.md", STYLE_SAMPLES)
    _write_json(root / "style-profile.json", {
        "source_type": "template", "platform": "general", "avg_sentence_length": 18,
        "dialogue_ratio": 0.35, "writing_directives": [
            {"directive": "信息通过角色的动作和反问带出", "do": "「那伞不卖？」她先看了眼价签。",
             "dont": "这家店有一条规矩：没有标价的东西不能卖。"}],
        "override_constraints": {},
        "voice_persona": {"narrator_role": None, "protagonist_voice_tone": None,
                          "dialogue_tag_preferences": [], "rhetoric_preferences_voice": [],
                          "rhythm_accelerators": [], "voice_lock": False}})
    _write_json(root / "ai-blacklist.json", {
        "version": "1.0.0", "words": ["不禁", "眼中闪过一丝", "心中涌起", "难以形容"],
        "whitelist": [], "categories": {}})
    _write_json(root / "world/rules.json", RULES)
    for slug, data in CHARACTERS.items():
        _write_json(root / f"characters/active/{slug}.json", data)
        _write(root / f"characters/active/{slug}.md",
               f"# {data['display_name']}\n\n- 核心驱动力：{data['core_drive']}\n- 说话方式：{data['speech_pattern']}\n")
    _write_json(root / "storylines/storylines.json", {
        "storylines": [{"id": "main-arc", "name": "试用期", "type": "type:main_arc"}], "relationships": []})
    _write_json(root / "storylines/storyline-spec.json", {"spec_version": 1, "rules": []})
    vol = root / f"volumes/vol-{VOLUME:02d}"
    _write(vol / "outline.md", outline())
    _write_json(vol / "storyline-schedule.json", {
        "active_storylines": ["main-arc"], "dormant_storylines": [], "convergence_events": []})
    _write_json(vol / "foreshadowing.json", {"foreshadowing": [
        {"id": "F-001", "description": "交班本最后一页的未结赊账", "scope": "medium",
         "planted_chapter": 1, "target_resolve_range": [8, 12], "status": "planned"}]})
    for c in range(1, TOTAL_CHAPTERS + 1):
        _write(vol / f"chapter-contracts/chapter-{c:03d}.md", contract(c))
    _write_json(root / "foreshadowing/global.json", {"foreshadowing": []})
    _write_json(root / "state/current-state.json", {
        "schema_version": 1, "state_version": chapters_done, "last_updated_chapter": chapters_done,
        "characters": {"xu-zhixia": {"location": "街角便利店"}}, "world_state": {},
        "active_foreshadowing": []})
    for c in range(1, chapters_done + 1):
        _write(root / f"chapters/chapter-{c:03d}.md", sample_chapter(c))
        _write(root / f"summaries/chapter-{c:03d}-summary.md",
               f"## 第 {c} 章摘要\n\n许知夏值第 {c} 个夜班，按店规打发了一位客人。\n")
        _write_json(root / f"evaluations/chapter-{c:03d}-eval.json", {
            "chapter": c, "metadata": {"gate": {"decision": "pass", "overall": 4.0, "revisions": 0}}})
    if chapters_done:
        _write(root / "storylines/main-arc/memory.md", "许知夏仍在试用期，店规已知两条。\n")
    _write_json(root / ".checkpoint.json", {
        "schema_version": 3, "last_completed_chapter": chapters_done, "current_volume": VOLUME,
        "orchestrator_state": state, "pipeline_stage": "committed" if chapters_done else None,
        "inflight_chapter": None, "revision_count": 0})
    return root


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit("usage: fixture.py <target_dir> [chapters_done]")
    done = int(sys.argv[2]) if len(sys.argv) > 2 else 0
    print(build_project(Path(sys.argv[1]), done))

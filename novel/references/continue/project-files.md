# 小说项目的文件

一个小说项目就是一个目录。下表说明每个文件是什么、由谁写。「引擎」指 `scripts/novel.py`；标「引擎」的文件不要手动改，也不要让角色改。

## 根目录

| 文件 | 内容 | 由谁写 |
|------|------|--------|
| `.checkpoint.json` | 进度与流程状态 | 引擎 |
| `brief.md` | 创作纲领：题材、核心冲突、主角、基调、每卷章数 | 开书时你和用户一起填；用户可随时改 |
| `style-profile.json` | 风格指纹：统计指标、写作指令、平台、声音设定（`voice_persona`） | world-builder（风格提取）；用户可改 |
| `style-samples.md` | 分场景的风格样本原文，写手的声音基准 | world-builder（风格提取）；用户可改 |
| `ai-blacklist.json` | AI 高频用语黑名单（`words`）与豁免词（`whitelist`） | 模板复制；用户维护 |
| `style-drift.json` | 风格漂移纠偏提示（有漂移时才存在） | 引擎 |
| `research/*.md` | 背景研究资料（可选） | 用户 |

## 设定

| 文件 | 内容 | 由谁写 |
|------|------|--------|
| `world/rules.json` | 世界规则表。`constraint_type` 为 hard 的是硬约束；`canon_status` 区分「已在正文确立」和「只是规划」 | world-builder；`canon_status` 的升级由引擎完成 |
| `world/*.md` | 世界设定的叙述文档 | world-builder |
| `world/terminology.json` | 术语标准写法（可选；有则启用术语一致性检查）。可用 `python3 scripts/tools/extract_terminology.py <项目目录>` 从世界规则和角色档案生成初稿，再手工补别名 | 用户 |
| `characters/active/{id}.md` / `.json` | 角色档案 / 结构化数据与角色契约 | world-builder；`canon_status` 的升级由引擎完成 |
| `characters/retired/` | 已退场角色 | world-builder |
| `characters/relationships.json` | 角色关系图 | world-builder |
| `storylines/storylines.json` | 全书故事线定义 | world-builder |
| `storylines/storyline-spec.json` | 故事线规范（LS 规则） | 开书时创建 |
| `storylines/{id}/memory.md` | 每条故事线的最新记忆（≤500 字） | 引擎（内容来自 summarizer） |

## 卷

| 文件 | 内容 | 由谁写 |
|------|------|--------|
| `volumes/vol-NN/outline.md` | 本卷大纲，每章一个 `### 第 N 章` 区块 + 9 个固定字段 | plot-architect，经引擎校验后生效 |
| `volumes/vol-NN/chapter-contracts/chapter-NNN.md` | 章节契约：事件、互动设计、质感锚点、冲突与抉择、验收标准 | plot-architect，经引擎校验后生效 |
| `volumes/vol-NN/storyline-schedule.json` | 本卷活跃故事线与交汇事件 | plot-architect |
| `volumes/vol-NN/foreshadowing.json` | 本卷伏笔**计划** | plot-architect |
| `volumes/vol-NN/review.md`、`report.json` | 卷末回顾与数据 | 卷末回顾流程 / 引擎 |

## 正文与记录

| 文件 | 内容 | 由谁写 |
|------|------|--------|
| `chapters/chapter-NNN.md` | 已入库的章节正文 | 引擎 |
| `summaries/chapter-NNN-summary.md` | 章节摘要 | 引擎（内容来自 summarizer） |
| `evaluations/chapter-NNN-eval.json` | 两位评审的原始结果 + 门控判定 | 引擎 |
| `state/current-state.json` | 角色位置、物品、关系等当前状态 | 引擎 |
| `state/changelog.jsonl` | 每章的状态变更记录 | 引擎 |
| `foreshadowing/global.json` | 伏笔**事实**索引：正文里实际埋设 / 推进 / 回收了什么 | 引擎 |
| `logs/chapter-NNN-log.json` | 章节日志：字数、分数、修订次数、风险标记 | 引擎 |
| `logs/continuity/` | 一致性校验报告；`latest.json` 是最近一份 | 引擎 |
| `logs/unknown-entities.jsonl` | 正文中出现但没建档的命名实体 | 引擎 |
| `logs/blacklist-suggestions.jsonl` | 评审建议加入黑名单的用语（不会自动加入，由用户决定） | 引擎 |

## 工作区

| 路径 | 内容 |
|------|------|
| `staging/` | 正在处理的章节的全部中间产物：初稿、评审、摘要、任务清单、检查报告。角色只能写这里。入库后清空 |
| `.novel.lock/` | 章节处理期间的快照与标记。存在即表示有章节在处理中 |

## 伏笔的两层

- **计划层**（`volumes/vol-NN/foreshadowing.json`）：规划师打算在哪一章埋、哪一段回收。可以调整
- **事实层**（`foreshadowing/global.json`）：正文里实际发生了什么。只在章节入库时、根据摘要员从正文提取的记录更新，状态只会前进（planted → advanced → resolved）

`scope` 为 `short` 的伏笔超过 `target_resolve_range` 的上限仍未回收，会在 `status` 里列为超期。`medium` / `long` 不做超期提示。

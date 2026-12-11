# Changelog

## v5.0.0

### 小说项目的目录名、文件名改为中文

**不兼容 v4.0.0 创建的项目**：旧项目（英文目录名）会被引擎拒绝并给出提示，不会被误读；没有提供自动迁移。Skill 自身的文件（`novel/` 下）、JSON 字段名、角色 ID、状态名、命令名不变。

1. **命名对照** — 完整列表见 `novel/references/continue/project-files.md`

   | 原名 | 现名 |
   |------|------|
   | `brief.md` / `style-profile.json` / `style-samples.md` | `创作纲领.md` / `风格指纹.json` / `风格样本.md` |
   | `ai-blacklist.json` / `style-drift.json` / `research/` | `用语黑名单.json` / `风格漂移.json` / `资料/` |
   | `world/rules.json` / `world/terminology.json` | `世界观/规则.json` / `世界观/术语.json` |
   | `characters/active/` / `characters/retired/` / `characters/relationships.json` | `角色/在场/` / `角色/退场/` / `角色/关系.json` |
   | `storylines/storylines.json` / `storyline-spec.json` / `{id}/memory.md` | `故事线/故事线.json` / `故事线规范.json` / `{id}/记忆.md` |
   | `volumes/vol-NN/` | `卷/第NN卷/` |
   | `outline.md` / `chapter-contracts/chapter-NNN.md` | `大纲.md` / `章节契约/第NNN章.md` |
   | `storyline-schedule.json` / `foreshadowing.json` / `new-characters.json` | `故事线排期.json` / `伏笔计划.json` / `新角色.json` |
   | `review.md` / `report.json` | `卷末回顾.md` / `卷末数据.json` |
   | `chapters/chapter-NNN.md` | `正文/第NNN章.md` |
   | `summaries/chapter-NNN-summary.md` | `摘要/第NNN章-摘要.md` |
   | `evaluations/chapter-NNN-eval.json` | `评审/第NNN章-评审.json` |
   | `state/current-state.json` / `state/changelog.jsonl` | `状态/当前状态.json` / `状态/变更记录.jsonl` |
   | `foreshadowing/global.json` | `伏笔/伏笔索引.json` |
   | `logs/chapter-NNN-log.json` / `logs/continuity/latest.json` | `日志/第NNN章-日志.json` / `日志/一致性/最新.json` |
   | `logs/unknown-entities.jsonl` / `logs/blacklist-suggestions.jsonl` | `日志/未建档实体.jsonl` / `日志/黑名单建议.jsonl` |
   | `staging/` | `工作区/`（其下的中间产物同样改为中文名） |

2. **保持不变** — `.checkpoint.json`、`.novel.lock/`（隐藏的引擎文件）；角色档案文件名和故事线目录名仍是它们的 ID（如 `角色/在场/lin-feng.json`、`故事线/main-arc/`），因为 ID 同时写在各 JSON 数据里
3. **命名集中到一处** — 引擎里所有项目路径都来自 `engine/common.py` 的一张表，其余模块和工具不再手写路径；元信息泄漏检查的路径规则也由这张表生成，只匹配路径形态（带扩展名或斜杠），正文里出现「大纲」「角色」这类普通词不会被拦
4. **文档与引擎对照测试** — `project-files.md` 列出的名字、引擎实际写出的文件、其他文档里提到的项目路径三者互相核对；Skill 内不允许残留旧英文名
5. **`project-files.md` 补全** — 补上此前漏列的 `世界观/资料建议.json`、`世界观/变更记录.md`、`角色/变更记录.md`、`卷/第NN卷/新角色.json`

## v4.0.0

### 从 Claude Code 插件改为可移植 Skill

1. **单一 Skill 目录** — 整个系统收进 `novel/`：`SKILL.md` + `roles/` + `scripts/` + `references/` + `templates/`。删除 `.claude-plugin/`、`hooks/`、`agents/`、`skills/`、`prompts/`。目标是任何支持 `SKILL.md`、能跑 Python、能读写文件的通用 Agent 工具
2. **Python 引擎** — 新增 `novel/scripts/novel.py`（标准库，无 bash / jq）。状态机、任务清单组装、脚本检查、门控判定、入库、滑窗调度、规划产物校验全部由引擎完成；调度方只需循环运行 `next` 并照 `action` 行动
3. **角色即子任务** — 角色不再是注册的 Agent。引擎给出完整的派发 prompt（指向角色文件和任务清单），由宿主的通用子任务执行；无子任务机制时可降级为主 Agent 依次扮演
4. **钩子改为引擎检查** — staging 路径约束改为入库时的快照比对（正式目录被绕过改动则拒绝入库）；滑窗一致性校验改为引擎在入库后挂起、完成前拒绝开始下一章
5. **写作回到子任务** — 移除外部 API 写手（`api-writer.py`）、Codex 评估后端、初稿对焦通道、独立的上下文规划步骤

### 评分精简

6. **质量评审 9 维 → 5 维** — 保留 plot_logic / character / pacing / style_naturalness / tonal_variance（权重 0.26 / 0.26 / 0.13 / 0.19 / 0.16）。伏笔处理和故事线连贯改为合规检查里的事实核对；沉浸感、情感冲击并入 pacing / character 的评估要点
7. **读者评估收成单一分数** — 内容评审的读者参与度只输出 overall_engagement + 读后感 + 可能跳读的段落；移除 6 维读者评分、情感弧线、平台信号预测和 full / lite 两档
8. **统计指标交给脚本** — 新增 `tools/style_stats.py`。黑名单命中率、破折号、句长标准差、段落长度变异系数、比喻密度由脚本统计，评审直接引用；评审只判断 AI 句式原型、对话区分度和风格贴合
9. **综合分由引擎计算** — 评审不再输出总分和放行建议。移除平台加权综合分、关键章双裁判
10. **格式硬门槛前移** — 润色两遍后仍有 error 级格式 / 元信息问题，直接停下交给用户，不再送评审
11. **修订范围二档** — 移除 `trivial` 档（它的触发条件与自身的排除条件互斥，从未生效）；保留 `targeted` / `full`
12. **硬门槛不再软化暂停** — 综合分低于 3.0 时，即使同时命中硬门槛，结论仍是「交给作者」而不是「自动修订」

### 其他

13. **风格漂移检测确定化** — 由引擎用脚本统计近 5 章平均句长并与基线比较，不再派发模型提取；移除对话比例记录和人性化技法干旱检测
14. **黑名单候选只记录不自动追加** — 写入 `logs/blacklist-suggestions.jsonl`，由用户决定
15. **规划产物由引擎校验和生效** — `plan-check` / `plan-commit` 取代调度方手动校验与移动文件；`volume-report` 取代卷末的手工统计
16. **黄金三章不再要求平台指南** — 前 3 章一律按黄金三章处理（读者参与度下限）；平台硬门仍只在有平台指南时检查
17. **各角色共用同一份叙述声音** — 润色编辑和质量评审现在拿到与写手相同的 `voice_persona`；声音词表里的词自动进入本章生效的黑名单白名单，不再出现「写手按预设用词、润色当 AI 腔改掉」
18. **写手看不到未揭示的世界规则** — 写手拿到的是过滤后的规则副本（已确立 + 本章契约引入的），不再是 `world/rules.json` 全文
19. **伏笔埋设核对** — 规划在本章埋设、入库后却没记录为已埋设的伏笔，会出现在 `chapter_done` 的 `foreshadowing_not_planted` 提示里
20. **契约引入的世界规则入库即确立** — 章节契约「世界规则约束」里点名、此前仍是 planned 的规则，在该章入库时由引擎升级为 established（不再依赖摘要员是否想起来提）；评审不再把这类规则记为「引用未确立规则」
21. **语域方差按本书声音评** — 评分标准不再默认「吐槽 / 互怼」才算语域变化，改为对照本书选定的 `voice_persona`；规划师写「声音节拍」时同样按本书声音，不再固定成嘴贱说书人
22. **检查点精简** — 移除 `ERROR_RETRY` 状态、`quick_start_step`、`pending_actions`（开书进度改为由 `status.quick_start_next` 根据已有文件判断）
23. **修复** — `world-builder` 角色文件里丢失的角色契约结构与退场保护返回格式（自 v2.0.0 合并时丢失）；世界规则读取字段与角色文件约定的 `rule` 不一致；`style-guide.md` 仍要求中文双引号、破折号限频（与现行直角引号、破折号零容忍矛盾）
24. **移除** — `docs/user/`、`docs/runbooks/`（描述旧插件命令）；`query-foreshadow` / `aggregate-quality` / `gc-scan` / `check-feedback-constraints` 脚本（功能并入引擎或无人调用）

### 尚未适配

- `eval/`、`scripts/` 下的校准与回归工具仍按旧的 9 维评分编写，目前不可用
- 评分权重与门控阈值未用人工标注数据重新校准
- 仅在 Claude Code 中实测（开书流程到黄金三章规划 1 次、单章流水线 2 次）

## v2.0.0

### 架构：9 Agent → 5 Agent 整合

1. **WorldBuilder 吸收 CharacterWeaver + StyleAnalyzer** — Mode 4-6（角色创建/更新/退场）+ Mode 7-8（风格提取/漂移检测）合并为 WorldBuilder 的 8 种运行模式
2. **ChapterWriter 吸收 StyleRefiner** — Phase 2 润色内化到 ChapterWriter，省去一次独立 Agent 调用
3. **QualityJudge 吸收 AudienceEval** — Track 3 读者参与度评估内化到 QualityJudge 的三轨验收流程
4. **3 步流水线** — 单章流水线从 CW→SR→Sum→AE→QJ 简化为 CW→Sum→QJ
5. **全 Agent Opus 统一** — 5 个 Agent 均使用 opus 模型

### 反朱雀统计特征检测（Anti-AI Detection Upgrade）

6. **7 指标风格自然度评分** — 从旧版 4 指标（黑名单+句式重复+破折号+匹配度）升级为 7 指标三区范围判定（新增句长标准差、段落长度 CV、叙述连接词密度、修饰词重复），含向后兼容退化
7. **统计分布目标（§2.8）** — 6 维度统计参照（句长方差、段落长度变异、词汇多样性、叙述连接词、语域混合、情感弧线），ChapterWriter 内隐参照
8. **人性化技法工具箱（§2.9）** — 12 种技法随机采样（thought_interrupt / sensory_intrusion / self_correction / emotion_whiplash 等），零配额设计
9. **黑名单扩展** — 45→82 词，新增 3 个分类（narration_connector 仅叙述禁/对话允、paragraph_opener、smooth_transition），增长上限 80→120
10. **style-profile 统计字段** — 新增 sentence_length_std_dev / paragraph_length_cv / emotional_volatility / register_mixing / vocabulary_richness（均 nullable）
11. **lint-blacklist.sh narration_only 感知** — 中文引号奇偶校验区分对话内/外命中，输出 narration_only_stats
12. **ChapterWriter C16-C18** — 句长方差意识 + 叙述连接词零容忍 + 人性化技法自然融入；Phase 2 新增步骤 6.5（连接词清除）+ 6.6（修饰词去重）
13. **QualityJudge 扩展输出** — anti_ai 新增 sentence_length_stats + statistical_profile + detected_humanize_techniques（不影响评分，供 dashboard 跨章统计）
14. **人性化技法跨章追踪** — 每 5 章检测 humanize_drought，含旧 eval 数据可用性前置检查

## v1.9.0

### M7：AudienceEval 读者视角评估

1. **AudienceEval Agent** — 第 9 个 Agent，以第一人称读者视角评估章节吸引力；4 套平台 persona（番茄碎片阅读者/起点付费追更者/晋江情感投入者/通用普通读者）
2. **6 维度读者评分** — continue_reading / hook_effectiveness / skip_urge / confusion / empathy / freshness，权重因平台而异
3. **跳读检测** — 标注 1-3 个最可能被读者跳过的段落（severity: high/medium）
4. **情感弧线** — 逐段采样情绪强度，分类弧线形状（V型/上升型/下降型/W型/平坦型等）
5. **平台信号** — 番茄（读完率/三日留存/追更冲动）、起点（首订/均订/月票）、晋江（留评/CP感/营养液）+ 第一人称一句话读后感
6. **参与门控** — 黄金三章 engagement<3.0 → revise；普通章 pass+engagement<2.5 → polish；失败降级到仅 QJ 门控
7. **Dashboard 读者参与度** — 新增读者参与度区块（6 维度均值、跳读警告、弧线分布、平台信号趋势、读后感）

### 其他

8. **Python venv 隔离** — 所有 scripts/*.sh 优先使用 .venv/bin/python3，fallback 系统 python3

## v1.8.0

### M5：上下文质量增强

1. **L1/L2 canon_status 生命周期** — 世界规则和角色契约支持 `established` / `planned` / `deprecated` 三态，ChapterWriter 仅以 established 为硬约束
2. **平台写作指南** — 新增 `templates/platforms/{fanqie,qidian,jinjiang}.md`，含节奏密度、章末钩子、设定展示、情感线、对话密度等平台差异化参数；`style-profile.json` 新增 `platform` 字段，编排器条件加载
3. **excitement_type 爽点标注** — L3 章节契约新增爽点类型（reversal/face_slap/power_up/reveal/cliffhanger/setup），QualityJudge pacing 维度叠加爽点落地评估，setup 章使用铺垫有效性替代标准
4. **用户文档** — `docs/user/quick-start.md` + `migration-guide.md`

### M6：黄金三章 + 受众评估

5. **Step F0 迷你卷规划** — 快速起步阶段为前 3 章生成 L3 契约 + 故事线调度 + 伏笔计划，试写获得与正式写作相同的 Spec-Driven 支撑
6. **题材→爽点映射表** — 6 大题材（玄幻/都市/科幻/历史/悬疑/言情）各自的黄金三章 excitement_type 分配规则
7. **题材特定黄金三章标准** — 各题材差异化评审标准 + Genre×Platform 无效/少见组合 WARNING
8. **平台硬门（Ch001-003）** — 番茄（200 字登场+冲突、章末钩子、反转/打脸/升级）、起点（体系存在感、immersion≥3.5）、晋江（行为展现人设、CP lead 登场、情感基调、style_naturalness≥3.5），任一 fail 强制 revise
9. **平台加权评分** — 三大平台各维度乘数，`overall_weighted = Σ(score_i × multiplier_i) / Σ(multiplier_i)`，门控决策使用加权分

### Review 修复

10. **Manifest Mode 架构统一** — 全插件从 `<DATA>` 注入改为路径引用，Agent 按需 Read；start/SKILL.md 重构（497→216 行，Steps A-G 提取到 quick-start-workflow.md）
11. **门控标签双枚举** — QJ 输出 `recommendation`（pass/polish/revise/review/rewrite），编排器映射为 `gate_decision`（pass/polish/revise/pause_for_user/pause_for_user_force_rewrite）
12. **StyleAnalyzer 工具修正** — 移除无效 SDK 工具，reference 模式改用 MCP 降级路径
13. **角色语癖降频** — 从强制每角色口头禅改为可选、每 3-5 章偶现，优先用说话风格区分角色
14. **标点限频规则** — 破折号≤1/千字、省略号≤2/千字、感叹号≤3/千字；对话统一中文双引号
15. **元数据补全** — marketplace.json 版本同步 0.2.0、MIT LICENSE、CI 覆盖 agents/skills 目录 + JSON 校验、eval schema enum 化

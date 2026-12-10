# 规划一卷

把一卷的大纲和每一章的章节契约规划出来，用户审核后生效。只在状态为 `VOL_PLANNING` 时进行（开书流程结束、或上一卷回顾完成后进入）。

命令是 `python3 SKILL_DIR/scripts/novel.py <命令> --project <项目目录>` 的简写。

## 步骤

1. **问用户对这一卷有没有方向上的要求**（可以没有）。比如「这卷要让师兄黑化」「节奏比上一卷快」

2. **派发规划师**：

   ```
   role-task plot-architect --mode volume [--request "<用户的方向要求>"]
   ```

   按返回的 `dispatch` 派发子任务。引擎已经把规划师需要的东西备齐：从哪一章开始、建议章数（来自 `brief.md` 的「每卷章数」）、上一卷回顾、已写章节的摘要、伏笔现状。第 1 卷在黄金三章之后规划时，引擎会自动让规划师**在已有三章的基础上扩展**，前三章的大纲和契约不会被改动。

3. **校验**：运行返回的 `then`（`plan-check`）。

   - `blocked`：`errors` 列出了具体问题（缺契约、跳章、字段缺失、故事线对不上等）。带着 `--request "修正：<errors>"` 回到第 2 步。不要手动去改规划产物
   - `plan_ready`：进入第 4 步

4. **用户审核**。把 `summary` 讲给用户：

   - 本卷章节范围和章数（`warnings` 里有「超出建议范围」时一并说明）
   - 活跃故事线和交汇事件
   - 每章一行：`第 N 章 | 阶段 | 故事线 | 爽点类型 | 冲突`（来自 `summary.chapter_list`）
   - 需要新建的角色（`summary.new_characters`）

   然后让用户选：

   | 选项 | 做法 |
   |------|------|
   | 确认，开始写（推荐） | 第 5 步 |
   | 调整方向，重新规划 | 记下用户的新要求，回到第 2 步 |
   | 先不定 | 停在这里。规划产物留在 `staging/` 里，下次从第 3 步继续 |

5. **生效**：运行 `plan-commit`。规划移入 `volumes/vol-NN/`，状态变为 `WRITING`。

6. **新角色建档**：`plan-commit` 结果的 `new_characters` 不为空时，按 `first_chapter` 从小到大逐个派发：

   ```
   role-task world-builder --mode character-create --request "<name>：<brief>，定位 <role>，首次出场第 <first_chapter> 章"
   ```

7. 告诉用户可以开始写了。用户要继续就按 SKILL.md 的「续写循环」。

## 设定改过之后

如果在上一卷写作期间改过世界规则或角色契约（见 `setting-update.md`），规划师读到的就是改过之后的设定，新一卷的契约自然以新设定为准，不需要额外处理。

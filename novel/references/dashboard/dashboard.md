# 进度看板

运行 `status`，把返回的数据按下面的版式讲给用户。只读，不改任何东西。数据里为 `null` 或空的部分，写「暂无数据」，不要编。

## 版式

```
**《{title}》**

| 项目 | 值 |
|------|---|
| 当前卷 | 第 {current_volume} 卷 |
| 已完成 | {last_completed_chapter} 章，{total_chars} 字 |
| 状态 | {state 的中文说明} |
| 进行中 | 第 {in_flight.chapter} 章（{in_flight.stage}）/ 无 |

**质量**
- 全书均分 {quality.average_overall}，近 10 章 {quality.recent10_average}
- 最高 / 最低：第 {best[0]} 章 {best[1]} / 第 {worst[0]} 章 {worst[1]}
- 低于 3.5 的章节：{quality.low_chapters}
- 经过修订：{quality.revised_chapters} 章；强制通过：{quality.force_passed_chapters} 章
- 读者参与度均值：{quality.average_engagement}

**伏笔**
- 活跃 {foreshadowing.active}，已回收 {foreshadowing.resolved}
- 超期未回收（短线）：{foreshadowing.overdue_short}

**需要留意**
- 一致性校验待完成：{sliding_window_pending}
- 风格漂移纠偏中：{style_drift_active}
- 未建档实体：{unknown_entities} 个
- 黑名单候选：{blacklist_suggestions} 条
```

## 状态说明

| state | 讲给用户的话 |
|-------|-------------|
| `QUICK_START` | 开书流程进行中 |
| `VOL_PLANNING` | 正在规划本卷 |
| `WRITING` | 写作中 |
| `CHAPTER_REWRITE` | 当前章节在修订 |
| `VOL_REVIEW` | 本卷已写完，等待卷末回顾 |

## 下一步建议

看板最后给一句下一步建议，按优先级取第一条成立的：

1. 有进行中的章节 → 「继续完成第 N 章」
2. 一致性校验待完成 → 「先完成最近 10 章的一致性校验」
3. 状态不是 `WRITING` → 按上表对应阶段的参考文档继续
4. 有超期伏笔或低分章节 → 「建议做一次质量回顾」
5. 其余 → 「继续写下一章」

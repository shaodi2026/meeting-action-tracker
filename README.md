# meeting-action-tracker

![Tests](https://img.shields.io/badge/tests-133%20passing-brightgreen) ![License](https://img.shields.io/badge/license-MIT-blue) ![Python](https://img.shields.io/badge/python-3.11%2B-blue)

把会议纪要一键变成可追踪、可升级提醒、可生成周报的行动项清单：自动提取负责人与截止日期，逾期分级升级，周报按人按项目汇总。

零依赖（仅 Python 标准库），不需要注册账号、不需要联网，纪要文件在本地完成全部处理。

## 快速上手（3 步跑通）

```bash
# 1. 解析示例纪要，看提取出的行动项
PYTHONPATH=src python3 -m meeting_action_tracker parse examples/sample_minutes.md --format text

# 2. 落盘为跟踪库，并更新一条行动项状态
PYTHONPATH=src python3 -m meeting_action_tracker parse examples/sample_minutes.md --output db.json
PYTHONPATH=src python3 -m meeting_action_tracker track --db db.json --id A001 --status done --on 2026-12-09

# 3. 看逾期升级清单，并生成周报
PYTHONPATH=src python3 -m meeting_action_tracker escalate --db db.json --as-of 2026-12-14
PYTHONPATH=src python3 -m meeting_action_tracker weekly --db db.json --week-of 2026-12-07 --as-of 2026-12-14
```

第 1 步的真实输出（本机实跑）：

```text
Title: 产品周会纪要
Date: 2026-12-07
Attendees: 张三, 李四, 王五, 赵六
Action items: 6
A001 | 张三 | due 2026-12-09 | 完成支付回调延迟排查报告
A002 | 李四 | due 2026-12-16 | 整理移动端崩溃日志，给出分类结论
A003 | 王五 | due 2026-12-10 | 更新上线检查清单
A004 | 赵六 | due 2026-12-12 | 补齐灰度监控看板
A005 | 李四 | due 2026-12-08 | 跟进客服工单分类
A006 | - | due - | 整理下周演示材料 [review: owner, due_date]
```

第 3 步升级清单的真实输出（本机实跑）：

```text
[抄送上级] A005 overdue 6d -> 李四, 上级（待指定）
  升级：行动项 A005「跟进客服工单分类」已逾期 6 天（截止 2026-12-08），已抄送 李四 的上级，请确认新的完成时间。
[抄送上级] A003 overdue 4d -> 王五, 上级（待指定）
  升级：行动项 A003「更新上线检查清单」已逾期 4 天（截止 2026-12-10），已抄送 王五 的上级，请确认新的完成时间。
[提醒负责人] A004 overdue 2d -> 赵六
  提醒：行动项 A004「补齐灰度监控看板」已逾期 2 天（截止 2026-12-12），请 赵六 尽快处理。
```

也可以直接跑完整演示（解析 → 跟踪 → 升级 → 周报）：

```bash
PYTHONPATH=src python3 examples/demo.py
```

演示中周报的真实节选（本机实跑）：

```text
# 会议行动项周报（2026-12-07 至 2026-12-13）

## 总览

- 行动项总数：6
- 已完成：1，完成率：16.7%
- 进行中/待办：5，已取消：0
- 逾期：4 项（其中标红 0 项）
- 本周新增：6 项，本周关闭：1 项

## 按人汇总

| 负责人 | 总数 | 已完成 | 完成率 | 未关闭 | 逾期 |
|---|---|---|---|---|---|
| 张三 | 2 | 1 | 50.0% | 1 | 1 |
| 李四 | 2 | 0 | 0.0% | 2 | 1 |
| 王五 | 1 | 0 | 0.0% | 1 | 1 |
| 赵六 | 1 | 0 | 0.0% | 1 | 1 |
```

## 功能

| 功能 | 说明 |
|---|---|
| 纪要解析 | 解析 Markdown / 纯文本纪要的标题、参会人、日期、议题段落；缺字段不报错，逐项报告待补 |
| 责任人提取 | 识别 `@张三`、`由李四负责`、`负责人：王五`、`Owner: Alice`、`assigned to Bob` 等写法 |
| 截止日期提取 | 绝对日期（2026-12-09、2026年12月12日、12月20日、Dec 20, 2026）与相对表述（3天内、下周五、本周三、明天、月底、within 5 days、next Friday），相对表述按会议日期换算 |
| 置信度与人工确认 | 每项给出负责人/截止/任务置信度；提不出或低置信的字段标记 `needs_review`，等人工确认，不默默猜测 |
| 状态机跟踪 | 待办 → 进行中 → 已完成 / 已取消，含重开与恢复；非法迁移（如已完成直接改已取消）被拒绝 |
| 逾期升级 | 逾期 1-2 天提醒负责人，3-6 天抄送上级，7 天以上标红周报；每次升级留审计记录 |
| 周报生成 | 按人、按项目汇总完成率，逾期清单、本周新增与关闭，输出 Markdown |
| CLI | `parse` / `track` / `escalate` / `weekly` 四个子命令，支持 JSON 与文本两种输出 |
| 持久化 | 跟踪库为单个 JSON 文件，可直接纳入版本管理或脚本流水线 |

## 逾期升级规则

| 逾期天数 | 等级 | 动作 |
|---|---|---|
| 0 | 无升级 | 无 |
| 1-2 天 | 提醒负责人 | 提醒负责人尽快处理 |
| 3-6 天 | 抄送上级 | 提醒负责人并抄送其上级（`--manager 张三=周经理` 指定） |
| 7 天及以上 | 标红周报 | 周报逾期清单中标红，并抄送上级 |

已完成、已取消或未设置截止日期的行动项不升级。

## 性能基准（本机实测）

运行 `PYTHONPATH=src python3 benchmarks/bench.py`，本机实测输出：

```text
parse: 500 minutes -> 3000 action items in 0.434s (1152.3 minutes/s)
weekly_stats: 10,000 items in 0.128s (total=10000, overdue=4584)
weekly_report: 10,000 items -> 315983 chars in 0.142s
escalate: 10,000 items -> 4584 escalations in 0.037s
total: 0.740s
```

即 500 份纪要解析提取 3000 条行动项约 0.43 秒，10,000 条行动项的周报统计与渲染均在 0.15 秒内。不同机器数字会有浮动。

## 作为库使用

```python
from datetime import date
from meeting_action_tracker import (
    ActionTracker, EscalationEngine, extract_action_items,
    read_minutes_file, render_weekly_markdown, week_bounds,
)

minutes = read_minutes_file("examples/sample_minutes.md")
items = extract_action_items(minutes)
tracker = ActionTracker(items)
tracker.complete("A001", date(2026, 12, 9))
records = EscalationEngine(managers={"李四": "周经理"}).escalate_all(tracker, date(2026, 12, 14))
start, end = week_bounds(date(2026, 12, 7))
print(render_weekly_markdown(tracker.all_items(), start, end, date(2026, 12, 14)))
```

## 与同类工具的差异

- 与通用待办应用（如 Todoist、滴答清单）相比：本工具从纪要原文出发，自动把「谁、做什么、什么时候前」从句子里提取出来，并保留原文行与置信度；待办应用需要逐条手动录入。
- 与会议 AI 助手（如飞书妙记、Otter）相比：本工具零依赖、纯本地、规则可审计，提取结果可复跑验证；AI 助手需要联网与账号，提取逻辑不可见。本工具适合已有纪要文本、只缺「落地追踪」这一步的团队。
- 与项目管理平台（如 Jira、Asana）相比：本工具只有一个 JSON 文件的重量，专注会议行动项的提取—升级—周报闭环，不做排期、工时与权限体系；需要重型协作时可把 JSON 作为导入源。

## FAQ

**纪要里没写日期怎么办？**
解析不会失败：日期缺失会记入警告，相对截止（如「3天内」）因无基准日会被标记待人工确认。也可以用 `parse --date 2026-12-07` 提供兜底会议日期。

**「下周五」到底是哪一天？**
按会议日期所在周的周一为周起点计算：下周五是下一周的周五。例如会议在 2026-12-07（周一），下周五是 2026-12-18，本周三是 2026-12-09。

**提取不出负责人或截止日期时会怎样？**
该字段留空并进入 `needs_review` 标记，置信度记 0，不会编造。之后可用 `track --id A006 --owner 张三 --due 2026-12-11` 补齐，标记随之清除。

**行动项状态可以随便改吗？**
不可以。状态机只允许合法迁移：待办可到进行中/已完成/已取消，进行中可到待办/已完成/已取消，已完成只能重开为进行中，已取消只能恢复为待办。非法迁移会被拒绝并报错。

**升级提醒会真的发消息吗？**
本工具生成升级清单与留痕记录（收件人、文案、等级、日期），不直接发送。把 `escalate --format json` 的输出接给你的邮件/IM 脚本即可发送；加 `--apply` 会把记录持久化到跟踪库。

**周报的完成率怎么算？**
完成率 = 已完成数 /（总数 − 已取消数）。已取消不计入分母，避免取消项拉低完成率；分母为 0 时记 0%。

**支持英文纪要吗？**
支持。`Date:`、`Attendees:`、`Owner: Alice`、`assigned to Bob`、`within 5 days`、`next Friday`、`Dec 20, 2026` 等写法均可解析。

## 测试

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

共 133 个测试，全部通过。覆盖纪要解析、责任人/截止提取、状态机、逾期升级、周报统计与 CLI 全流程，并包含随机对照测试：相对日期换算与逐日推算的朴素对照、周报统计与朴素计数对照、状态机全部迁移组合与参考表对照、逾期分级与阈值参考对照。

## 项目结构

```text
src/meeting_action_tracker/
  models.py      数据模型（行动项、纪要、升级记录）
  parser.py      纪要解析（容错、缺字段报告）
  extractor.py   责任人/截止日期/任务提取与置信度
  tracker.py     状态机跟踪与 JSON 持久化
  escalation.py  逾期分级升级与审计留痕
  report.py      周报统计与 Markdown 渲染
  cli.py         parse/track/escalate/weekly 子命令
tests/           unittest 测试（133 个）
examples/        示例纪要与端到端演示
benchmarks/      性能基准
ci/tests.yml     GitHub Actions 工作流（Python 3.11/3.12）
```

## License

MIT，见 [LICENSE](LICENSE)。

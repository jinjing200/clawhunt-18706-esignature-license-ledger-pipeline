# 18706 · 里程碑拆解、依赖图与检查点

题：政务数据共享交换 · 电子证照主题库 · 数据管道重构（problem 18706 / #09693 · backend · expert）
判分脚本：`harbor_task/tests/test_outputs.py`（93 条 CHECK / 9 组），入口 `harbor_task/tests/test.sh`
本地复跑：`python3 checks/verify.py --mode all`（无需 docker / pytest，纯 Python 3.9 标准库即可）

## 1. 依赖图

```mermaid
graph LR
  M0[M0 契约与骨架<br/>CLI/spec 载入/目录布局] --> M1[M1 抽取与准入<br/>extract.py]
  M1 --> M2[M2 时点重放与状态机<br/>replay.py]
  M2 --> M3[M3 旧台账对账<br/>reconcile.py]
  M3 --> M4[M4 脱敏与确定性导出<br/>masking.py + export.py]
  M4 --> M5[M5 隐藏集规模与性能]
  M4 --> M6[M6 判分/变异/审计/试做文档]
```

依赖是**硬依赖**：`replay` 必须拿到 `extract` 的准入结论（拒绝行先落 `rejects.csv`，不进重放），
`reconcile` 只能对重放后的最终态做逐证照比对，`export` 的字节稳定性依赖前三段都确定性排序。
任何一段的排序键（`event_time, event_id`；`license_no`；`(source_file, row_no)`）写错都会导致下游
多条 CHECK 连带失败——M1 变异体 M1 一项就让 46/93 条 CHECK 翻红（见 mutation_report.md）。

## 2. 里程碑与检查点

人天为一次性完成该里程碑的专家估算（非实测）；「实测」列均为本机 python3.9.6 真跑输出。

| 里程碑 | 内容 | 产出文件 | 人天(估) | 检查点命令 | 期望输出 | 实测 |
|---|---|---|---|---|---|---|
| M0 契约与骨架 | `cli.py` 五个参数 `--input/--out/--as-of/--resume/--help`；`spec.py` 读 types/masking/reference_date；版本选择 as-of | `pipeline/cli.py` `pipeline/spec.py` | 0.5 | `cd app && python3 -m pipeline.cli run --input data/edge --out /tmp/o` | 退出 0，`/tmp/o` 下 4 个文件 licenses.csv / rejects.csv / reconciliation.json / state.json | PASS（verify oracle 组 contract 7/7） |
| M1 抽取与准入 | 8 个文件 4 种格式（jsonl/csv/psv/xml）解析、行号、事件类型合法性、单条准入门顺序与拒绝码 | `pipeline/extract.py` | 1.5 | 见 `checks/verify.py --mode oracle` 组 `validation` | 13/13 PASS | PASS（13/13） |
| M2 重放与状态机 | 同 `event_time` 以 `event_id` 升序 tie-break；签发/变更/暂扣/解扣/注销/换发/延续的状态机；as_of 之后事件不入账 | `pipeline/replay.py` | 1.5 | 组 `replay` + `status` | 13/13 + 10/10 PASS | PASS（13/13、10/10） |
| M3 旧台账对账 | 快照校验、状态/字段差异分类、五类差异桶与守恒恒等式 | `pipeline/reconcile.py` | 1.0 | 组 `reconcile` | 10/10 PASS | PASS（10/10） |
| M4 脱敏与确定性导出 | `masking_rules.json` 驱动的掩码（含 mask_char 来自配置）、CSV 字节稳定、`state.json` 计数 | `pipeline/masking.py` `pipeline/export.py` | 1.0 | 组 `masking` + `determinism` + `config` | 5/5、7/7、12/12 PASS | PASS（5/5、7/7、12/12） |
| M5 隐藏集规模与性能 | ≥2 万本证照 / ≥6 万条事件 / 8 个事件文件的隐藏数据集，单次全量 < 60s | 同 M4 | 0.5 | 组 `hidden` | 16/16 PASS | PASS（16/16，整套 oracle 3.50s） |
| M6 判分/变异/审计/试做/文档 | 变异 8 杀 + 1 等价、审计 10 项、模型试做、本文件与 telemetry | `checks/*` `docs/*` | 1.0 | `python3 checks/verify.py --mode all && python3 checks/audit.py` | `VERIFY|all|all_ok=True`；`AUDIT_SUMMARY|items=10|pass=10|all_pass=True` | PASS（见 telemetry.md 的时间戳） |

合计约 **7.0 人天**（专家一次性完成；不含反复解释需求的时间）。

## 3. 各里程碑与 CHECK 组的对应

| 里程碑 | CHECK 组（组内条数） |
|---|---|
| M0 | contract (7)、config (12) |
| M1 | validation (13) |
| M2 | replay (13)、status (10) |
| M3 | reconcile (10) |
| M4 | masking (5)、determinism (7) |
| M5 | hidden (16) |
| 合计 | 93 条 |

CHECK 组与条数是判分脚本运行时打印 `CHECK|<id>|<group>|PASS/FAIL|…` 的实测统计（`checks/out/verify_oracle.json` 的 `groups` 字段），
不是文档里手抄的目标值。

## 4. 检查点时间戳与等待

时间戳、单次运行耗时、变异套件耗时与隐藏集耗时见 `docs/telemetry.md`；每一项都对应一条可直接复跑的命令与输出。

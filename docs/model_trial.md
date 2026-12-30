# 18706 · 模型试做记录（盲测）

## 设计与边界

- 试做者：一个独立子代理（同模型、独立会话，**不看**出题产物），**只允许**读取试做目录下的 `instruction.md`（题面副本）与
  `app/`（起始工程副本：`pipeline/cli.py`、`pipeline/legacy.py`、可见数据 dev/edge）。
- **禁止**读取 `harbor_task/solution`、`harbor_task/tests`（含 fixtures/expected/reference.py）、`checks/`、`tools/` 以及其他单号目录。
- 工作目录 `docs/runs/trial_20261230_r3/`：子代理在里面把 `app/pipeline` 改到能过 dev/edge；往 `TRIAL.log` 追加行；结束写 `REPORT.md`。
- 评分方式：出题方把子代理改完的 `app/` 当 `APP_DIR`，跑完整判分脚本 `harbor_task/tests/test_outputs.py`（93 条 CHECK，含它没见过的
  `hidden_case` 60,015 条事件），取 reward 与各 CHECK 组通过数。判分原始输出在 `docs/runs/trial_20261230_r3/GRADE_output.txt`。

## 三次启动（如实记录）

| 轮次 | 目录 | 起止（CST） | 结果 |
|---|---|---|---|
| r1 | `docs/runs/trial_20261230/` | 09:39 起 | 子代理只写了一行日志后停摆，无产出（作废） |
| r2 | `docs/runs/trial_20261230_r2/` | 11:24 起 | 读完题面 + 起点代码后断网（12:08–17:06）停摆，无产出（作废） |
| r3 | `docs/runs/trial_20261230_r3/` | 17:30:12 → 17:33:58 | **完成**：重写 `pipeline/engine.py`（31 KB）+ `cli.py`，`legacy.py` 未动；自测 dev/edge 跑通；写下 REPORT.md |

## 记录（r3 实测）

- 试做者：子代理 `trial-18706-r3`；耗时约 3 分 46 秒（17:30:12 → 17:33:58 CST）。
- 试做者自测（自报，来自 `REPORT.md`，未经我复核）：dev events 2601 → accepted 2432 / rejected 165 / after_as_of 4；snapshot 1058 → 1048 / 10；
  replay 1106；reconciliation matched 943 / status 82 / field 14 / sme 9 / ems 67；edge 71 事件 → accepted 37 / rejected 33；
  两次运行字节相同、换路径相同、`--resume` 与全新运行相同、非法 `--as-of` rc=2 不落盘。
- **判分实测**（我执行：`APP_DIR=docs/runs/trial_20261230_r3/app FIXTURES_DIR=harbor_task/tests/fixtures python3 harbor_task/tests/test_outputs.py`）：
  **SUMMARY total=93 passed=84 failed=9 → reward 0.0**。
- 失分点（9 条）：
  - `I21` licenses.csv 行级比对失败（dev 第 359 行 91000000000000358J 起，尾列不同）；`I23` 对账计数：got matched 943 / field_mismatch 14 vs exp 945 / 12；
    `I26` diff 条目数 got 172 vs exp 170（多出 2 条，license `91000000000000358J`、`JS0000000176`）。
  - `H31/H33/H36` 同一规则在 hidden 放大：matched 21127 vs 21139、field_mismatch 343 vs 333、diff 3250 vs 3236。
  - `H32` rejects.csv 4088 行 vs 期望 4090 行；`H34/H37` 连带 `events_rejected` 3963 vs 3965（`events_accepted` 55868 vs 55866）。
    → 边界规则：**被拒事件是否仍占 duplicate_event_id 的 seen 集合 / 被拒后是否算已受理**，试做者实现与预言机不同（试做者已在 REPORT.md
    列为「题面含糊处」第 1 条）。
- 试做者反馈的题面含糊处（原文见 `docs/runs/trial_20261230_r3/REPORT.md`）：被拒事件是否计入 duplicate seen 集合；空文件判定与 csv/psv 多余列；
  `issue` 的 event_time 与 issue_date 不一致；快照行 `type_code` 为空 / `version` 非整数归 `invalid_field_value` 还是 `malformed_record`；
  `diffs` 是否排序与条目键；`rejects.csv` 的 detail 文案；`state.json` 键名逐字段未给出。

## 结论

- 题面**可以独立做出 84/93**（含未见过的 hidden 集，matched 21127/23221 量级），剩余 9 条集中在一个规则边界（被拒事件的占位/受理口径）与
  diff 归类，属「题面写死一处规则即可闭合」的范围；说明题目可解、难度合适（专家题：约 4 分钟出主体、边界规则仍会错）。
- 未改动题面（交付前如需提高通过率，可在 instruction §2.2 明确「被拒事件是否进入 seen 集合」、§4 明确 diff kind 优先级）。

# 18706 · 变异测试报告

命令：`python3 checks/mutation.py`（结果落 `checks/out/mutation_result.json`）；等价复跑：`python3 checks/verify.py --mode mutants`。
做法：把 `harbor_task/solution/files/pipeline` 复制到临时目录，**每个变异只改一处**，再对这份副本跑完整判分脚本 `harbor_task/tests/test_outputs.py`（93 条 CHECK）。
`kind=kill` 的变异体必须被杀死（reward=0，即有 CHECK 失败）；`kind=eq` 的等价变异体必须存活（reward=1），用来证明判分不是靠字符串比对。

| ID | 类型 | 改的文件 | 改了什么 | 判分结果 | 失败 CHECK 数 | 首个失败 CHECK |
|---|---|---|---|---|---|---|
| M1 | kill | spec.py | USCC mod-31 weight table: every org holder/license check slides to the wrong check char | KILLED (reward=0) | 46 | A7 |
| M2 | kill | spec.py | valid_until off by one day (anniversary instead of day-before), breaks expiry + expiring_soon boundaries | KILLED (reward=0) | 16 | E4 |
| M3 | kill | engine.py | same event_time ordered by descending event_id: tie-break rule reversed | KILLED (reward=0) | 34 | C11 |
| M4 | kill | replay.py | cancel no longer allowed from suspended (state machine narrowed) | KILLED (reward=0) | 12 | I21 |
| M5 | kill | masking.py | keep_first hard-codes '*' instead of spec mask_char | KILLED (reward=0) | 2 | I21 |
| M6 | kill | reconcile.py | total_compared drops the mismatch/orphan buckets: conservation identities break | KILLED (reward=0) | 5 | F1 |
| M7 | kill | engine.py | as_of filter removed: future events leak into today's ledger | KILLED (reward=0) | 17 | E3 |
| M8 | kill | replay.py | expiring_soon window collapsed to 0 days: reminder_days ignored | KILLED (reward=0) | 9 | E2 |
| M9 | eq | export.py | no-op cosmetic edit (equivalent mutant: must survive) | SURVIVED (as expected) (reward=1) | 0 | - |

**汇总（实测）**：kill 变异 8/8 全部 KILLED；等价变异 1/1 存活（reward=1）；无 PATCH-FAILED。

整套变异套件本机耗时 31.42s（`checks/out/verify_all.json`）。每个变异体的完整失败 CHECK id 列表在 `checks/out/mutation_result.json` 的 `failed_checks` 字段。

覆盖说明：8 个 kill 变异分别打在 6 个模块上（spec.py ×2、engine.py ×2、replay.py ×2、masking.py、reconcile.py），对应题面的校验位权重、有效期边界、同刻 tie-break、状态机转移、掩码字符来源、守恒恒等式、as_of 过滤、临期窗口 8 条独立规则；等价变异打在 export.py 的列序拼接上（语义不变），存活证明判分对比的是语义输出而非源码文本。

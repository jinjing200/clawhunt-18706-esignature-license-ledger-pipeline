# 18706 · 反作弊审计

命令：`python3 checks/audit.py`（机器可跑，10 项；结果 `checks/out/audit_result.json`，`all_pass=true`）
审计时间（UTC，脚本写入）：`2026-12-30T01:36:29Z`

| 编号 | 审计项 | 结果 | 证据 |
|---|---|---|---|
| AU1 | solution uses no network / no verifier references / no dataset-name branching / no credentials | PASS | 0 hits across solution/ (10 files) |
| AU2 | instruction.md does not leak verifier ids, oracle files or /tests paths | PASS | 0 hits in instruction.md |
| AU3 | environment/ ships no hidden fixture, no expected/ and no oracle script | PASS | 0 leaky paths in environment/ |
| AU4 | environment/app/pipeline is the broken legacy start, not the reference solution | PASS | {"env_pipeline_files": 3, "identical_to_solution": []} |
| AU5 | verifier compares live CLI output against oracle-produced expected/ on 3 datasets | PASS | {"expected_mentions": 22, "dataset_mentions": 44, "check_count": 94} |
| AU6 | verifier never imports solver code; it runs the CLI as a subprocess | PASS | 0 pipeline imports; subprocess used |
| AU7 | Dockerfile / app perform no network access or package installs | PASS | no pip/apt-get/curl/wget/npm token in environment/ |
| AU8 | reference solution imports only the Python standard library | PASS | all imports stdlib (checked against sys.stdlib_module_names) |
| AU9 | no wall-clock / unseeded randomness / salted hash() in solution or verifier | PASS | 0 hits |
| AU10 | visible data comes with no answer key under environment/ | PASS | 0 expected/ files under environment/ |

## 判分设计上的反作弊要点（人工复核）

1. **隐藏集不在题包里**：`harbor_task/environment/` 只有 dev / edge 两个可见数据集，没有 `expected/`、没有 `hidden_case`、没有 `reference.py`（AU3、AU10 实测 0 命中）。判分时 `tests/fixtures/hidden_case`（14 文件 / 22MB / 60,015 条事件 / 23,221 条旧台账行 / 24,175 本重放证照）才挂进来。
2. **期望值是独立预言机算的**：`tests/fixtures/reference.py`（694 行）与 `solution/files/pipeline` 不共享代码，由 `tests/fixtures/gen_hidden.py` 生成数据时同时产出 `expected/summary.json`；判分脚本只把「被测 CLI 真跑出来的输出」与这份 expected 逐字段比对。
3. **换配置再跑一遍**：除 hidden 外，判分脚本还用与可见数据不同的 `license_types` / `reference_date` / `masking_rules` 配置跑 `dev_case`（组 `config` 12 条），按数据集名或路径硬编码的解法在这组会翻红。
4. **不许 import 解法**：判分脚本只以子进程方式调用 `python3 -m pipeline.cli run …`，不 import 任何 `pipeline.*` 模块（AU6）；参考答案里没有网络模块、没有对 `/tests` 或 expected 路径的引用、没有 `hidden_case|dev_case|edge_case` 名字分支、没有读环境变量（AU1）。
5. **确定性**：解法与判分脚本里没有 `datetime.now()` / 未播种 `random` / 加盐 `hash()`（AU9）；同一输入连跑两次 dev、edge 全部产物 sha256 一致（`checks/out/verify_determinism.json`）；hidden 组还有一次重跑逐字节比对（CHECK H15）。
6. **不靠字符串比对**：等价变异 M9（列拼接处无语义改动的改写）存活且 reward=1，说明判分比的是语义输出（见 mutation_report.md）。
7. **环境不联网**：`environment/Dockerfile` 只 `FROM python:3.11-slim` + `COPY app/ /app/`，无 pip/apt/curl/wget（AU7）；参考解与判分脚本只用标准库（AU8）。

未被机器覆盖、需要买方知情的残余风险：判分脚本本身没有做「改输入文件顺序后结果不变」的洗牌实验（数据生成器固定了文件内顺序），如果做题方按文件名排序依赖了生成顺序，可能存在未被抓到的巧合通过；这一点在隐藏集上由 8 个不同格式文件 + 独立预言机的组合把概率压得很低，但不为零。

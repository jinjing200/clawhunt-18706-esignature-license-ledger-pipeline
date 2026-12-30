# problem 18706 · 政务数据共享交换 · 电子证照主题库（数据管道重构 · 专家）

- 对应平台单：problem 18706（#09693，`[客户代发] B4 数据管道重构·政务系统·专家`，$110，bid 108871）
- 题目标识：`18706-daas-esignature-license-shared-ledger`
- 交付物：`harbor_task/`（Harbor 四件套：任务说明、环境、参考解、判分测试）+ `docs/`（里程碑 / 变异 / 审计 / 试做 / 遥测）+ `checks/`（本机复跑脚本与实测输出）

## 目录

```
harbor_task/
  task.toml                      # 元数据、verifier/agent 超时、镜像与资源
  instruction.md                 # 题面（目标、spec、准入、重放、对账、输出、确定性、验收口径）
  environment/
    Dockerfile                   # FROM python:3.11-slim，无联网无装包，COPY app/ /app/
    app/pipeline/                # 起始工程：能跑但错的 legacy 实现 + CLI 契约（cli.py / legacy.py）
    app/data/dev|edge/           # 可见数据集（合成）+ spec
  solution/
    solve.sh                     # 把参考解装进 $APP_DIR/pipeline 并跑一次 dev
    files/pipeline/              # 参考解 9 个模块，纯标准库（1,162 行）
  tests/
    test.sh                      # Harbor verifier 入口 → /logs/verifier/reward.txt + reward.json
    test_outputs.py              # 93 条 CHECK / 9 组（626 行，纯标准库）
    fixtures/
      reference.py               # 独立预言机（694 行），与 solution 不共享代码
      dev_case/ edge_case/       # 可见集 + expected
      hidden_case/               # 判分时才挂载的隐藏集（60,015 事件 / 23,221 台账行 / 24,175 证照 / 22MB）
docs/
  milestones.md                  # 依赖图（mermaid）+ M0–M6 检查点 + 人天
  mutation_report.md             # 8 杀 + 1 等价，逐个体列出失败 CHECK
  anti_cheat_audit.md            # 10 项审计 + 残余风险
  model_trial.md                 # 盲测试做记录
  telemetry.md                   # 时间戳 / 等待 / 耗时 / 规模 / token 口径
  runs/trial_20261230_r3/        # 完成的盲测试做原始目录、TRIAL.log、REPORT.md、GRADE_output.txt（r1/r2 停摆，留档）
checks/
  verify.py                      # --mode oracle|empty|mutants|determinism|all
  mutation.py                    # 单点变异套件
  audit.py                       # 反作弊审计（静态）
  out/*.json                     # 实测输出
SOURCES.md                       # 来源与授权说明
meta.json / meta-files.json      # 文件清单与 sha256
```

## 一条命令复跑（无需 docker / pytest）

```bash
python3 checks/verify.py --mode all    # 期望：VERIFY|all|all_ok=True
python3 checks/audit.py                # 期望：AUDIT_SUMMARY|items=10|pass=10|all_pass=True
```

## 客户 6 条验收标准 → 本包证据（逐条对照）

| 客户 AC | 本包对应物 | 可复跑命令 → 期望输出 |
|---|---|---|
| 1. 一个 Harbor 任务环境（说明 / 环境 / 参考解 / 判分测试齐全，环境可稳定复现） | `harbor_task/instruction.md`、`task.toml`、`environment/`、`solution/`、`tests/` 全部就位；`environment/Dockerfile` 仅 `FROM python:3.11-slim` + `COPY app/`，无网络无装包；数据由生成器可重算（seed 固定），判分环境只用标准库 | `python3 checks/verify.py --mode all` → `ORACLE reward=1 checks=93/93 seconds=3.5 ok=True`；`python3 checks/verify.py --mode determinism` → dev/edge 各 5 个产物 `identical: True` |
| 2. 参考解通过判分，空提交不通过 | 参考解 `solution/files/pipeline`（9 模块）在 edge/dev（换配置）/hidden 三套数据全过 93 条 CHECK；legacy 起始工程只过 21/93 | `python3 checks/verify.py --mode oracle` → `reward=1 checks=93/93`；`--mode empty` → `reward=0 checks=21/93`（`checks/out/verify_oracle.json`、`verify_empty.json`） |
| 3. 测试经变异测试验证并附结果 | `checks/mutation.py` 8 个单点 kill 变异（spec×2、engine×2、replay×2、masking、reconcile）+ 1 个等价变异；报告 `docs/mutation_report.md` + `checks/out/mutation_result.json` | `python3 checks/mutation.py` → `summary: kill mutants 8/8 killed; equivalence mutants 1 survived`（31.42s） |
| 4. 附里程碑拆解、依赖图、各里程碑检查点 | `docs/milestones.md`：mermaid 依赖图 M0→M1→M2→M3→M4→{M5,M6}；每个里程碑有产出文件、人天、检查点命令、期望输出与实测值；附 CHECK 组 → 里程碑映射 | 打开 `docs/milestones.md`；对应实测统计在 `checks/out/verify_oracle.json` 的 `groups` |
| 5. 交付前完成一次模型试做与反作弊审计并附记录 | `docs/model_trial.md`（盲测：子代理只看 `instruction.md` + `environment/app`，不看 solution/tests；r3 完成，判分实测 **84/93 reward 0.0**，失分 I21/I23/I26/H31–H34/H36/H37；原始目录 `docs/runs/trial_20261230_r3/`）；`docs/anti_cheat_audit.md` + `checks/out/audit_result.json`（10 项全 PASS） | `python3 checks/audit.py` → `AUDIT_SUMMARY|items=10|pass=10|all_pass=True`；试做评分 84/93 见 `docs/model_trial.md` 的「记录（r3 实测）」段 |
| 6. 附来源与授权说明 | `SOURCES.md`：全部数据由本包生成器合成，零第三方素材、零真实个人/企业信息；算法依据为公开国家标准（GB 32100-2015 统一社会信用代码、GB 11643 公民身份号码）文字描述自行实现 | 打开 `SOURCES.md`；机器核对：`python3 checks/audit.py` 的 AU8（只 import 标准库）、AU3/AU10（environment 不含答案） |

另含客户附注要求的「时间戳 / 等待时长 / token 记录」：见 `docs/telemetry.md`（时间戳与耗时为实测；token 无平台口径可核验，已如实注明不编数字）。

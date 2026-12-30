# 18706 · 遥测：时间戳、等待时长、耗时与 token

机器：用户的 Mac（darwin，zsh），`python3` = 3.9.6（CommandLineTools），无 docker / 无 pytest / 无 pip。
容器判分镜像声明为 `python:3.11-slim`（`harbor_task/environment/Dockerfile`），但本题所有实测数字都在本机 3.9.6 上真跑得出——
两个版本都只用标准库，不依赖版本特性。

## 1. 实测时间戳与耗时（本机真跑，2026-12-30 CST）

| 事件 | 时间（CST） | 耗时 | 命令 | 结果文件 |
|---|---|---|---|---|
| 参考解安装 + 题包首轮全量判分 | 12-30 09:04 | 3.4s | `python3 checks/verify.py --mode oracle` | `checks/out/verify_oracle.json` |
| verify all 一轮（oracle+empty+mutants+determinism） | 12-30 09:34:22 → 09:34:55 | 36.57s 总 | `python3 checks/verify.py --mode all` | `checks/out/verify_all.json` |
| ├ oracle | 09:34:22 | 3.50s | 同上 | reward=1，93/93 |
| ├ empty（legacy 起始工程） | 09:34:23 | 1.17s | 同上 | reward=0，21/93 |
| ├ mutants（9 个体，含 1 等价） | 09:34:23 → 09:34:55 | 31.42s | `python3 checks/mutation.py` | `checks/out/mutation_result.json` |
| └ determinism（dev + edge 各跑两次比对 sha256） | 09:34:55 | 0.38s | `python3 checks/verify.py --mode determinism` | `checks/out/verify_determinism.json` |
| 反作弊审计 10 项 | 12-30 09:36:29 | <1s | `python3 checks/audit.py` | `checks/out/audit_result.json` |

判分脚本内部的实际运行次数（`tests/test_outputs.py`）：对 edge_case 跑 1 次默认 as-of + 1 次 `--as-of` 覆盖 + 1 次 `--resume`；
对 dev_case（换配置）跑 1 次；对 hidden_case（60,015 条事件 / 23,221 条旧台账行）跑 1 次全量 + 1 次重跑做逐字节确定性比对。
全部 6 次 CLI 调用 + 全部比对在 3.50s 内完成，其中 hidden 单次约 1.3s（判分脚本 3.50s 减去两次可见集与比对开销）。

## 2. 数据规模

| 数据集 | 位置 | 事件数 | 旧台账行 | 重放证照数 | 体积 |
|---|---|---|---|---|---|
| dev（可见） | `harbor_task/environment/app/data/dev` | 2,601 | 1,058 | 1,106 | 728K |
| edge（可见，最小边界例） | `harbor_task/environment/app/data/edge` | 71 | 22 | 20 | 40K |
| hidden（判分时才挂载） | `harbor_task/tests/fixtures/hidden_case` | 60,015（8 文件：4 jsonl + 2 csv + 1 psv + 1 xml） | 23,221 | 24,175 | 22M（含 expected） |

数字来自各数据集 `expected/summary.json` 的 `ledger` 段（`events_total / snapshot_rows_total / replay_licenses`），
是生成器写入并由预言机独立算出的计数，且判分时会被被测 CLI 的输出逐字段核对。

## 3. 产物规模

- 参考解：`harbor_task/solution/files/pipeline/` 9 个模块共 1,162 行（cli 29、engine 222、export 52、extract 331、masking 31、reconcile 125、replay 171、spec 199、`__init__` 2）。
- 判分脚本：`tests/test_outputs.py` 626 行，93 条 CHECK / 9 组。
- 独立预言机：`tests/fixtures/reference.py` 694 行；隐藏集生成器 `tests/fixtures/gen_hidden.py`。
- 题面：`instruction.md` 19,269 字节（7 节）。
- 起始工程：`environment/app/pipeline/legacy.py` 177 行（能跑但错的单文件旧脚本）。

## 4. 等待时长

- 本次补壳（verify.py / audit.py / docs / meta）从 09:32 到 09:45，期间没有需要人等的环节：全部命令本地同步执行，**人工等待 = 0**。
- 最长单步等待 = `verify.py --mode all` 的 36.57s（其中变异套件 31.42s，9 个变异体各跑一次完整 93 条 CHECK）。
- 模型试做（盲测）由独立子代理执行，起止时间与时长记录在 `docs/model_trial.md`；那部分有真实等待（由子代理跑，不占用出题方）。
- 在 VM 容器里跑（docker build + tests/test.sh）的等待未实测：本机没有 docker，`environment/Dockerfile` 的构建时长留给买方环境；参考上限 `task.toml` 的 `[verifier] timeout_sec = 900`（实测 3.5s，余量 250 倍）。

## 5. token

- 造包过程（数据生成、参考解、判分脚本、变异、审计、文档）由出题方子代理完成，**平台没有把 token 用量暴露给本机脚本**，这里没有可核验的 token 计数——不编数字。
- 可核验的替代口径：题面 19,269 字节、参考解 1,162 行、判分脚本 626 行、预言机 694 行、文档 5 篇。如果买方需要 token 口径，建议按贵方对「读 19KB 题面 + 写约 1,200 行 Python」的模型计费口径换算。
- 盲测试做子代理的 token 同样未暴露；`docs/model_trial.md` 里只记时间戳、输出规模与得分，不编 token。

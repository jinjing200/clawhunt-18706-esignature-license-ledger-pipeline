# 来源与授权说明（problem 18706）

## 1. 结论

本包**不含任何第三方素材、不含真实生产数据、不含真实个人或企业信息**。所有数据、题面、参考解、判分脚本、文档均为本次交付新写，
可以在 AI 模型训练与评测场景下自由使用、改写与再分发；不存在需要附带许可证的第三方文件。

## 2. 逐项来源

| 类别 | 来源 | 授权 / 合规 |
|---|---|---|
| 数据集（dev / edge / hidden，含 spec 与旧台账快照） | 本包内生成器合成：`harbor_task/tests/fixtures/gen_hidden.py`（preset `hidden` seed 18706、preset `dev` seed 18707）与 `tools/gen_edge.py`（手写边界例） | 自建，无第三方权利；证照号 / 姓名 / 手机 / 邮箱全为生成的假值：姓名是 `机构01429公司` / `人员36107` 这类模板串，邮箱是 `u58807@example.gov.cn`（RFC 2606 保留的 example 域族），手机是随机 138/139 号段的虚构值、姓名证件号由随机串加国标校验位拼成，不指向任何真实主体 |
| 题面 `instruction.md` | 新写（作者原创），业务背景为公开的「政务数据共享交换 / 电子证照」常识描述，未引用任何具体政府系统文档原文 | 原创 |
| 参考解 `solution/files/pipeline` | 新写，纯 Python 标准库 | 原创 |
| 判分脚本 `tests/test_outputs.py`、独立预言机 `tests/fixtures/reference.py` | 新写，纯标准库；两者不共享代码，期望值由预言机生成 | 原创 |
| 校验算法 | 依据公开国家标准自行实现，仅使用公开的算法描述，未复制任何标准文本或第三方代码：统一社会信用代码 18 位 mod 31 加权校验（GB 32100-2015）、公民身份号码 18 位 mod 11-2 校验（GB 11643） | 标准本身为公开规范；代码为本包原创实现 |
| 文档 `docs/*` | 本包实测数据与作者说明 | 原创 |
| 容器镜像 | `python:3.11-slim`（Docker Hub 官方镜像，运行期由 Harbor 平台拉取，本包不内嵌） | 官方镜像，按其自身许可（PSF / Docker 官方条款）使用；本包未修改也未再分发镜像层 |

## 3. 数据脱敏与防泄漏声明

- 所有姓名（模板串如 `机构01429公司`、`人员36107`）、证件号、手机号、邮箱均为生成器按规则合成，不对应任何真实主体；
  号码由随机串 + 国标校验位拼成，能通过校验但属于随机测试值，不指向真实登记对象。
- `harbor_task/environment/` 只有 dev / edge 两个可见数据集，不含 `expected/`、不含 `reference.py`、不含 `hidden_case`（`checks/audit.py` AU3/AU10 实测 0 命中）。
- 判分用的隐藏集 `tests/fixtures/hidden_case` 只在判分时挂载到 `/tests`，做题期不可见。
- 本包不含任何 API key、token、cookie、内网地址或真实系统凭据（`checks/audit.py` AU1 扫描 0 命中）。

## 4. 复现方式

```bash
cd harbor_task/tests/fixtures
python3 gen_hidden.py --out /tmp/regen_hidden --preset hidden   # 2.4s，14 个文件与随包 hidden_case 逐字节相同（实测 diff=0）
python3 gen_hidden.py --out /tmp/regen_dev --preset dev         # 0.2s，events/spec/snapshot/expected/summary.json 与随包 dev_case 相同；仅 expected/meta.json 的 files 清单顺序受 os.walk 顺序影响
python3 ../../../tools/gen_edge.py                              # 重写 edge_case（手写边界例，固定值）
cd ../../..
python3 checks/verify.py --mode all
```

复现性实测（2026-12-30，本机 python3.9.6）：hidden 集重生成 14/14 文件 sha256 一致；dev 集 14 个文件里 13 个一致（仅 `expected/meta.json` 的文件清单顺序不同，数据与期望摘要一致）。

# 电子证照共享主题库 · 数据管道重构（政务数据共享交换）

## 0. 背景与目标

市政务数据共享交换平台要建一本「电子证照主题库」。各发证委办局把证照生命周期事件
（签发 / 变更 / 暂扣 / 解扣 / 注销 / 换发 / 延续）以各自习惯的格式丢进 `events/`，平台另有一份
旧版台账快照 `snapshot/baseline_snapshot.csv`。下游（一网通办、电子证照核验、监管）读的是
同一本主题库，今天的结果必须和明天、后天对同一份输入重跑出来的字节完全一样，且能够向审计
解释每一笔「为什么是这个状态、为什么被拒、为什么和旧台账不一样」。

`/app/pipeline/` 里是一段能跑但错的 legacy 单文件导入脚本（`pipeline/legacy.py`，其文档字符串
列出了它已知的错处）。请把它**重构成分阶段的确定性管道**，并保持 CLI 契约不变：

```
python3 -m pipeline.cli run --input <dir> --out <dir> [--as-of YYYY-MM-DD] [--resume]
```

输入目录布局（`--input`）：

```
<dir>/
  spec/license_types.csv     证照类型 × 版本生效表
  spec/masking_rules.json    脱敏规则
  spec/reference_date.txt    默认 as_of（一行 YYYY-MM-DD）
  events/*.{jsonl,csv,psv,xml}   各委办局的证照事件文件（可嵌套子目录）
  snapshot/baseline_snapshot.csv 旧台账快照
```

`/app/data/dev`（约 1.1 千本证照 / 2.6 千条事件）与 `/app/data/edge`（每条规则的最小边界例，20 本证照）
是可见数据集，供你自测。判分时会用一份**未随题发布的隐藏数据集**（≥2 万本证照、≥6 万条事件、
8 个事件文件）以及这两个可见数据集的另一套配置来运行你的 CLI。只能使用 Python 3 标准库；
运行环境不联网。

硬约束：判分环境里 `tests/` 对你不可见、也不会被你的代码读到；任何把期望答案写死、按数据集名/
路径分支、读环境变量或外部文件取巧的做法都算不合格。所有结论必须由输入数据算出来。

---

## 1. spec 文件

### 1.1 `spec/license_types.csv`
表头：`type_code,type_name,version,effective_from,effective_to,holder_kind,number_prefix,number_length,valid_months,grace_days,reminder_days,holder_id_rule`

| 列 | 含义 |
|---|---|
| `type_code` / `type_name` | 证照类型代码 / 名称 |
| `version` | 该类型的版本号（整数） |
| `effective_from`, `effective_to` | 该版本生效区间（含端点；`effective_to` 为空表示至今） |
| `holder_kind` | `org`（法人）或 `person`（自然人） |
| `number_prefix` | 证照号前缀，多个用 `|` 分隔（如 `91|92`） |
| `number_length` | 自然人证照号总长度（法人固定 18） |
| `valid_months` | 有效期月数 |
| `grace_days` | 延续宽限天数（自 `valid_until` 次日起算） |
| `reminder_days` | 临期提醒天数（`valid_until - as_of <= reminder_days` 即临期） |
| `holder_id_rule` | 持证主体证件号校验规则：`uscc`（统一社会信用代码 GB 32100-2015，18 位 mod 31）或 `idcard`（居民身份证 GB 11643，18 位 mod 11-2，末位可为 X） |

**版本选择（as-of by issue_date）**：给定 `type_code` 与日期 `d`，在 `effective_from <= d <= effective_to`
（`effective_to` 为空视为无上限）的行里取 `(effective_from, version)` 最大的一行。
该 `type_code` 一行都没有 → `unknown_license_type`；有行但都不适用 → `no_applicable_type_version`。

### 1.2 `spec/masking_rules.json`
```json
{"mask_char": "*", "rules": {"<field>": {"op": "...", ...}}}
```
`field` ∈ `holder_name`、`holder_id`、`contact_phone`、`contact_email`；`mask_char` 可被换成任意单字符
（隐藏数据集会用 `#` 之类），**必须从 spec 读，不许写死 `*`**。`op` 三种：
- `keep_first`（`keep`, `tail`）：保留前 `keep` 个字符，后面追加 `tail` 个掩码字符（`tail` 是掩码长度，不是保留长度）。
- `keep_edges`（`prefix`, `suffix`）：长度 > `prefix+suffix` 时保留前 `prefix` 与后 `suffix` 个字符，中间填掩码；否则整串掩码。
- `email_local`（`keep_local_first`, `local_mask_len`）：`local@domain` 保留 local 前 `keep_local_first` 个字符 + `local_mask_len` 个掩码 + `@domain`；无 `@` 时直接 `v[:keep_local_first] + mask*local_mask_len`。

空值/None 一律输出空串。脱敏只作用于 `licenses.csv` 的四个 PII 列；`rejects.csv`、`reconciliation.json`
里不得出现任何原始 PII。

### 1.3 `spec/reference_date.txt`
一行 `YYYY-MM-DD`，是未传 `--as-of` 时的 as_of 参考日。`--as-of` 覆盖它；`--as-of` 不是合法日期（如
`2026-02-30`）时 CLI 以非零退出码结束，且**不得写出** `state.json`。

---

## 2. 事件的提取与准入（ingest）

### 2.1 文件发现与行号
`events/` 下递归找扩展名 ∈ {`jsonl`,`csv`,`psv`,`xml`} 的文件，按相对 input 目录的 POSIX 相对路径
（如 `events/e1_events.jsonl`）升序处理。每个文件的记录行号 `row_no` 从 1 开始（跳过空行；
表头、XML 根不算行号）。文件内记录严格按出现顺序处理。

- **jsonl**：逐行 `json.loads`；解析失败或不是 JSON 对象 → 拒 `malformed_record`（`detail` = `json` /
  `json_not_object`），不注册 event_id。
- **csv**：标准 CSV（可能带 UTF-8 BOM 需去掉）。**psv**：`|` 分隔，首行为表头。两种格式：
  - 文件为空（去尾空行后无内容）→ 一条 `row_no=0` 的 `malformed_record`（`detail=empty_file`）；
  - 表头缺任一事件列 → 一条 `row_no=0` 的 `malformed_record`（`bad_header`）；
  - 数据行宽度 ≠ 表头列数 → `row_no` 该行 `malformed_record`（`bad_row_width`）；
  - 其余按列名取值并 `strip()`。
- **xml**：每个 `<event>` 元素（文档顺序）的文本内容是一段 JSON 对象；XML 解析失败 →
  `row_no=0` 的 `malformed_record`（`xml_parse`）；某元素文本不是 JSON 对象 → 该 `row_no` 的
  `malformed_record`（`xml_event_json`）。

事件列（12 个）：`event_id,event_time,event_type,type_code,license_no,holder_id,holder_name,contact_phone,contact_email,issue_date,replaces,changes`。
非字符串标量按字符串处理，缺失/None 视为空串。

`changes` 列：
- 空串 / `{}` / 缺省 → 无变更（None）；
- JSON 对象（jsonl/xml 的 `changes` 可为对象或字符串；csv/psv 里是字符串）→ 每个 key 必须 ∈
  `{holder_name,contact_phone,contact_email}`，值必须是非空字符串；否则 `invalid_change_field`
  （`detail=unknown_change_field:<k>` 或 `empty_change_value:<k>`）；
- psv 里 `changes` 用 `k=v;k=v` 写法（分号分段、每段必须有 `=`）；
- 语法本身坏（JSON 解析不了 / psv 段无 `=`）→ `malformed_record`。

### 2.2 逐条准入门（顺序即优先级）
1. `changes` 解析阶段已报错的那条 → 按 §2.1 的 reason（`invalid_change_field` 或 `malformed_record`），不注册 event_id；
2. `event_id` 为空 → `missing_field`（`detail=event_id`），**不**注册；
3. `event_id` 已在本轮更早出现过 → `duplicate_event_id`，不注册（先到者生、后到者拒，去重是全局的、按文件路径与行序）；
4. 通过 2–3 的 event_id 立即注册（即使后面被拒，同一 id 再来也算重复）；
5. `event_time`、`event_type`、`license_no` 任一为空 → `missing_field`（`detail` 为第一个缺的列名）；
6. `event_time` 不是 `YYYY-MM-DDTHH:MM:SS` 且日期时间合法 → `invalid_datetime`；
7. `event_type` ∉ `{issue,change,suspend,reinstate,cancel,reissue,renew}` → `unknown_event_type`；
8. 按事件类型补校验：
   - `issue`：`type_code,holder_id,holder_name,contact_phone,contact_email,issue_date` 任一为空 → `missing_field`；`issue_date` 非法 → `invalid_date`；
   - `change`：`changes` 为空 → `missing_field`（`detail=changes`）；
   - `reissue` / `renew`：`replaces`、`issue_date` 任一为空 → `missing_field`；`issue_date` 非法 → `invalid_date`；
   - `suspend` / `reinstate` / `cancel`：无额外列要求。

通过全部准入门的才进入第 3 节的重放；未通过的写入 `rejects.csv` 并计入 `events_rejected`。

---

## 3. as_of 与事件重放（replay）

- 所有通过准入的事件按 `event_time[:10] <= as_of` 划为**生效**，其余划为 `events_after_as_of`
  （只计数，不拒绝、不进 `rejects.csv`）。
- 生效事件按 `(event_time, event_id)` 升序（字典序）依次重放；这个顺序与文件顺序、行号无关。
- 维护每本证照一条记录。每条事件若被接受则 `last_event_id / last_event_time` 更新为该事件；被拒则状态不变。

### 3.1 各事件类型的规则与拒绝码（按检查顺序）
**issue**
1. 版本选择（§1.1），失败 → `unknown_license_type` / `no_applicable_type_version`；
2. 持证人证件号按所选版本 `holder_id_rule` 校验 → `invalid_holder_id`；
3. 证照号校验：`org` 必须是合法统一社会信用代码且以该版本某个 `number_prefix` 开头（否则
   `invalid_license_no` / `license_no_prefix_mismatch`）；`person` 必须以首个前缀开头、其余位全数字、
   总长 = `number_length`（否则 `invalid_license_no`）；
4. 该 `license_no` 已存在：现存状态为 `cancelled` → `cancelled_number_reuse`，否则 → `duplicate_license_no`；
5. 接受：新记录 `status=active`，`issue_date=valid_from=事件的 issue_date`，
   `valid_until = issue_date + valid_months 个月 − 1 天`（月末对齐，如 2023-02-28 + 60 月 → 2028-02-29 → 2028-02-28），
   `replaces` = 事件的 `replaces`（issue 一般为空），`replaced_by` 为空；记录该版本选中的 `version`、`type_name`、
   `grace_days`、`reminder_days`（后两者用于后续 renew / 状态判定）。

**change**：证照不存在 → `license_not_found`；状态 ≠ `active` → `illegal_transition`；
否则只更新 `changes` 里的字段（部分变更不碰其它字段）。

**suspend**：不存在 → `license_not_found`；状态 ≠ `active` → `illegal_transition`；否则 → `suspended`。
**reinstate**：不存在 → `license_not_found`；状态 ≠ `suspended` → `illegal_transition`；否则 → `active`。
**cancel**：不存在 → `license_not_found`；状态 ∉ {`active`,`suspended`} → `illegal_transition`；否则 → `cancelled`。

**reissue / renew**（新证照号 `license_no`，旧证照号 `replaces`）：
1. `replaces` 不存在 → `license_not_found`；
2. 旧证照状态 ≠ `active` → `illegal_transition`；
3. 事件带了 `type_code` 且 ≠ 旧证照 `type_code` → `type_mismatch`；
4. 仅 `renew`：`event_time` 的日期 > 旧证照 `valid_until + grace_days` → `renew_beyond_grace`；
5. 新 `license_no` == `replaces` → `duplicate_license_no`；新号已存在（cancelled → `cancelled_number_reuse`，否则 → `duplicate_license_no`）；
6. 以旧证照的 `type_code` + 事件的 `issue_date` 选版本，再做与 issue 相同的持证人/证照号校验（校验用的持证人证件号 =
   事件的 `holder_id`，为空则沿用旧证照的）；
7. 接受：新记录 `status=active`，`type_code` 继承旧证照，`holder_id/holder_name/contact_phone/contact_email`
   取事件里给出的值，没给的沿用旧证照；`valid_from=issue_date`，`valid_until` 同 issue 公式；`replaces`=事件值，
   `replaced_by` 为空；**旧证照**变 `superseded`、`replaced_by`=新号，旧证照的 `last_event_id/last_event_time`
   也更新为这条换发事件。

### 3.2 以 as_of 结算状态（`licenses.csv` 的 `status` 列）
- 已是 `cancelled` / `superseded` / `suspended` → 原样；
- 否则 `valid_until < as_of` → `expired`；
- 否则 `(valid_until − as_of).days <= reminder_days` → `expiring_soon`；
- 否则 `active`。

---

## 4. 旧台账快照与对账

### 4.1 快照校验
`snapshot/baseline_snapshot.csv`，表头需含
`license_no,type_code,holder_id,holder_name,contact_phone,status,issue_date,valid_until,version`
（缺列 → 一条 `row_no=0` 的 `malformed_record`）。数据行逐条校验、按顺序首个失败的原因入 `rejects.csv`
（`source_file=snapshot/baseline_snapshot.csv`、`event_type=snapshot`、`event_id/event_time` 为空）：
1. 行宽度 ≠ 表头列数 → `malformed_record`；
2. 任一列（含 `version`）为空 → `missing_field`；
3. `license_no` 在本文件内重复 → `duplicate_snapshot_row`；
4. `status` ∉ {`active`,`expiring_soon`,`expired`,`suspended`,`cancelled`,`superseded`} → `invalid_status`；
5. `issue_date` / `valid_until` 非法日期 → `invalid_date`；
6. `version` 不是整数 → `invalid_field_value`；
7. 用快照 `type_code` + `issue_date` 选版本（`unknown_license_type` / `no_applicable_type_version`）；
8. 持证人证件号校验（`invalid_holder_id`）、证照号校验（`invalid_license_no` / `license_no_prefix_mismatch`）。
通过者为「有效快照行」。

### 4.2 逐证照对账（重放的最终态 vs 有效快照行）
按 `license_no` 升序合并两侧：
- 只有快照有 → `snapshot_missing_event`；
- 只有重放有 → `event_missing_snapshot`；
- 两侧都有：先比 `status`，再比字段 `holder_id, holder_name, contact_phone, valid_until, type_code, version`
  （重放侧用**未脱敏**的原始值，`version` 用整数）：
  - `status` 不同 → `status_mismatch`（`fields` = 排序后的全部不同项，含 `"status"`）；
  - `status` 同、字段有差 → `field_mismatch`（`fields` = 排序后的差异字段名）；
  - 全同 → `matched`（不计入 `diffs`）。
`counts` 含五类计数与 `total_compared` = 五类之和。

---

## 5. 输出（写到 `--out` 目录）

### 5.1 `licenses.csv`（UTF-8，`\n` 换行）
表头（16 列，顺序固定）：
`license_no,type_code,type_name,version,status,issue_date,valid_from,valid_until,replaces,replaced_by,holder_name,holder_id,contact_phone,contact_email,last_event_id,last_event_time`
- 行按 `license_no` 严格升序（字节序）；`version` 输出整数文本；
- 四个 PII 列按 §1.2 脱敏；`valid_until`/`last_event_time` 为 ISO 文本。

### 5.2 `rejects.csv`
表头 8 列：`source_file,row_no,event_id,event_time,event_type,license_no,reason_code,detail`。
`source_file` 用相对 input 目录的 POSIX 路径（快照固定 `snapshot/baseline_snapshot.csv`）；
含准入被拒的事件、重放被拒的事件、快照被拒的行；按 `(source_file, row_no, event_id)` 升序。
`detail` 为自由文本（不参与比对）；其余 7 列为准。

### 5.3 `reconciliation.json`
```json
{
  "schema": "ecl-reconciliation/v1",
  "as_of": "YYYY-MM-DD",
  "counts": {"matched":0,"status_mismatch":0,"field_mismatch":0,"snapshot_missing_event":0,"event_missing_snapshot":0,"total_compared":0},
  "diffs": [{"license_no":"...","kind":"status_mismatch","fields":["status"],"snapshot_status":"active","replay_status":"cancelled"}],
  "ledger": {"events_total":0,"events_accepted":0,"events_rejected":0,"events_after_as_of":0,
             "snapshot_rows_total":0,"snapshot_rows_valid":0,"snapshot_rows_rejected":0,"replay_licenses":0},
  "conservation": {"events_identity":true,"snapshot_identity":true,"replay_identity":true,"snapshot_total_identity":true,"ok":true}
}
```
- `events_total = events_accepted + events_rejected + events_after_as_of`
  （`events_total` 为四个事件文件里解析出的全部记录条数，含被拒的与 as_of 之后的；`events_rejected` 含准入被拒 + 重放被拒；
  `replay_licenses` 为最终主题库行数）；
- `snapshot_rows_valid = matched + status_mismatch + field_mismatch + snapshot_missing_event`；
- `replay_licenses = matched + status_mismatch + field_mismatch + event_missing_snapshot`；
- `snapshot_rows_total = snapshot_rows_valid + snapshot_rows_rejected`；`ok` 为四者合取；
- `diffs` 只含 `status_mismatch` / `field_mismatch` / `snapshot_missing_event` / `event_missing_snapshot`，
  每项含 `license_no, kind, fields, snapshot_status, replay_status`（缺侧状态为空串）。

### 5.4 `state.json`
```json
{"schema":"ecl-state/v1","as_of":"YYYY-MM-DD",
 "watermark":{"event_time":"...","event_id":"..."},
 "processed_files":[{"path":"events/e1_events.jsonl","sha256":"<64 hex>","records":28}],
 "counts": <与 reconciliation.ledger 相同>}
```
- `watermark` = 所有**被接受**事件里 `(event_time, event_id)` 最大者；一条都没接受则为 `null`；
- `processed_files` 按路径升序列出每个事件文件：`path`、文件内容 `sha256`、该文件里解析出的记录条数（含被拒条）。

---

## 6. 确定性、幂等与增量

- 同一输入、同一 as_of 两次运行，四个输出**逐字节相同**（`\n` 换行、无时间戳、无随机、无字典序依赖）；
- 输出与输入目录放在哪里无关（拷贝到别的路径跑，字节相同）；
- 重跑同一 `--out`（不带 `--resume`）覆盖为相同字节；
- `--resume`：在已有 `--out` 上增量重跑，结果必须与「对当前完整输入做一次全新运行」逐字节相同。
  允许在 `--out` 下放自己的缓存（如 `.work/` 子目录），但不得改变四个契约文件；
  输入文件内容变了（sha256 不同）或新增了排序在前面的文件时必须自动退回全量重算；
- 规模：隐藏数据集上一次运行必须在 **30 秒**内完成（CPU 2 核、4 GB 内存、无第三方库）。

---

## 7. 验收（判分脚本会做的事）

判分脚本用一份独立预言机（不引用你的代码）生成的期望值，在 edge / dev / hidden 三套数据上与你的
输出逐项比对，共 90 余条断言，覆盖面即上文每一节：

- **契约**：CLI 退出码、四文件存在、表头/列序、排序、`--as-of` 覆盖、非法 `--as-of` 拒绝、`version` 为整数文本；
- **脱敏**：任何原始姓名 / 证件号 / 手机号 / 邮箱不得出现在任何输出；掩码字符与三种 op 必须来自 spec；
- **准入校验**：§2.2 与 §3.1、§4.1 的每个 reason_code 至少有一个最小例；`rejects.csv` 不漏不重；
- **重放**：版本按 `issue_date` 选；事件按 `(event_time,event_id)` 而非文件顺序生效；状态机合法/非法迁移；
  换发/延续的 `supersedes` 关系与 `replaced_by`；重复证照号/注销号复用；e2e 状态在 as_of 下的 `expired`/`expiring_soon`；
- **对账与守恒**：五类计数、`diffs` 的 kind 与差异字段、四条守恒恒等式、ledger 与 `state.json` 一致；
- **确定性与增量**：两跑字节相同、换路径相同、`--resume` 等价于全新运行并真实增量（新增文件后 `events_total +1`）；
- **隐藏集**：≥2 万本证照 / ≥6 万事件 / 8 个事件文件（jsonl×4、csv×2、psv×1、xml×1）、≤30 秒、六种状态齐全、
  每行都有审计线索（`last_event_id` 与 `last_event_time` 非空）。

交付形式：改好的代码留在 `/app/pipeline/`（可保留原 CLI 入口），不要求写文档；判定只看判分脚本的
`reward.txt`（全部断言通过为 1，否则 0）。

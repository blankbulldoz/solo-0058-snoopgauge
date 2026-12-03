# 交班排查结论 · 雾梁楼 incident（`examples/incident.json`）

- 任务分支：`task/r010-run-wz_jfmd3`；规则版本：`snoopgauge-1`（见 `snoopgauge/__init__.py`）
- 原录制：`examples/incident.json`，13 个刻度 `[0,13)`，14 条事件，7 份数据报；6 端口、2 VLAN（110：inject/desk/leaf/route/aux；220：inject/desk/aux/lab）
- 两套既有策略（计时相同 `member_ttl=9 / router_ttl=3 / withdraw_wait=3`，无静态 pinned）：
  - **左 `left`**：`unknown=flood`（未登记组 VLAN 泛洪）
  - **右 `right`**：`unknown=routers`（未登记组仅路由器端口）
- 本结论全部数字由仓库引擎复算产出，机器台账见 [`out/comparison.md`](./out/comparison.md)、[`out/comparison.json`](./out/comparison.json)；21 项事实自检见 [`out/self-check.txt`](./out/self-check.txt)，`python3 -I diagnosis/replay_diagnosis.py` 可完整再生。

## 0. 一句话结论

1. **最早的资格变化**是 t3 第一条事件 `i-edge` 处理前，上联端口 `route` 在 VLAN110 的动态路由器资格按 `i-query@t0 + router_ttl=3 = deadline 3` 到期失效（journal 留痕，cause=timeout）；t4 `i-down` 随后清掉 `desk` 在两个 VLAN 的监听表项。值班员怀疑一（上联查询续得太晚）在控制面时序上**客观成立**。
2. **首个有镜像支撑的预测偏差要分策略看**：右策略（仅路由器）最早是 **t4 的 `i-during@route` 判 `unexpected`（额外副本）**——该帧在 `i-route[1,6)` 窗口内被目击，而右策略在 t4 预测零出口；左策略（泛洪）在 t4 恰被泛洪命中，其最早（也是全录制唯一）偏差是 **t5 的 `i-after@route` 判 `missing`（预计却未见）**——`i-route[1,6)` 在 t5 仍覆盖且无目击，左策略却预测泛洪到 route。
3. **镜像空窗**是 leaf 的两扇窗 `i-leaf-before[1,4)` 与 `i-leaf-after[5,10)` 之间唯一漏掉的 **t4（`i-during@leaf` = uncovered，未知，不是漏投）**；空窗结束后第一帧 **`i-after`（t5.1）在 leaf 上被 `i-leaf-after` 覆盖并目击（`i-after@leaf`），证据恢复**（左 `confirmed` / 右 `unexpected`，仓库 `--check=incident` 固定了这两条）。
4. 两个单条件对照复放表明：**提前续路由器资格只改变 VLAN110 的 route 切片**（且在左泛洪策略下出口集合根本不变；在右策略下能把 t4 的 route 目击解释为路由器副本，却会在 t5 制造一个与原始镜像冲突的 route `missing`，且任何早于 t3 的续期还会与 `i-edge@route` 无目击冲突）；**重连后立即补报会把 t5 的 `i-after`(110) 与 `i-other`(220) 从“未登记宽扇出”收敛为仅 `desk`**；在左策略下用原始镜像再判定，这会让实际目击到的 `i-after@leaf`、`i-other@lab` 由 `confirmed` 翻成 `unexpected`（右策略下这些副本本就判 `unexpected`，补报只额外把 `i-after@desk` 转为 confirmed）。
5. 现有观测**支持“t3 资格到期 + t4 清表 + t5 补报迟到期间按未登记转发”这条基线（左策略）链条**，但**不足以在两项怀疑之间定唯一根因**：t4 的 leaf 在空窗、aux 从未镜像，关键刻度出口集合不完整；route 的“t4 有、t3/t5 无”交替图案是两套单条件故事都不能完全闭合的 crux。
6. 下次同时序复现、只允许在一个**原先没有镜像的端口**于空窗刻度 t4 加一次观测：**选 `aux`（VLAN110）**。`i-during@aux` 若被目击，可排除“仅 route 路由器交付”的怀疑一单独机制、支持泛洪归因；若确认无副本，则把 t4 已证副本集合缩到 `{route}`、指向“路由器资格实际续命”（怀疑一），但因 leaf 仍在缺口内，只能缩小范围、不能定案。

---

## 1. 复核方法与入口（交班可独立重做）

```bash
# A. 一键再生全部对照输入、台账、凭据并跑 21 项自检（退出码非 0 即有事实被破坏）
bash diagnosis/replay.sh

# B. 仓库自带生产工作流（含 incident 固定断言）
python3 -m snoopgauge --check=incident      # 已实测通过；.project-runtime.json 列出的 16 项 --check 均通过

# C. 起服务用浏览器/HTTP 逐项核对
python3 -m snoopgauge --port 8846
#   浏览器 → http://127.0.0.1:8846 →「编辑 / 导入」→ 选 diagnosis/inputs/*.json
curl -s -X POST http://127.0.0.1:8846/api/study \
  -H 'Content-Type: application/json' \
  --data-binary @diagnosis/inputs/incident.cf-b-desk-immediate.json
curl -s -X POST http://127.0.0.1:8846/api/verify \
  -H 'Content-Type: application/json' \
  --data-binary @diagnosis/out/receipts/incident.base.receipt.json
```

已通过 HTTP 实测：4 份凭据 `/api/verify` 全部 `valid=true`；6 份输入 `/api/study` 结果与脚本一致。凭据指纹（`out/receipts/`）：

| 凭据 | fingerprint（前 16） |
| --- | --- |
| `incident.base.receipt.json` | `4f432b86ece771cc…` |
| `cf-a-router-renew-early.receipt.json` | `b58404dbd89619ac…` |
| `cf-a-router-renew-boundary.receipt.json` | `668e26f6dc15ebb5…` |
| `cf-b-desk-immediate.receipt.json` | `65e0cd2b2483f8ad…` |

---

## 2. 时间线与“最早的资格变化”

规则要点（`PROJECT_SPEC.md`、`snoopgauge/replay.py`）：每个新刻度的**第一条事件前**先执行 `expire(tick)`，期限 `deadline <= tick` 即失效；同刻按 `seq` 依次生效。`down` 推进链路代次并清除该端口在**所有 VLAN** 的动态监听与路由器发现；`up` 后只继续配置的静态资格（本录制 `pinned=[]`），动态表必须重新获取。

| 位置 | 事件（可在 `examples/incident.json` 核对） | 资格/状态变化（journal 事实） |
| --- | --- | --- |
| t0.0 | `i-query`：query，`port=route, vlan=110` | 学习动态路由器 `(110,route)`，来源 `i-query`，**deadline=0+3=3**，effect=`router-learned` |
| t0.1 | `i-main-report`：report，desk/110/`239.4.10.9` | 监听 `(110,G,desk)` learned，deadline=9 |
| t0.2 | `i-other-report`：report，desk/220/G | 监听 `(220,G,desk)` learned，deadline=9 |
| t2.0 | `i-steady` 帧（inject→110） | 两策略均 `registered`，出口 `[desk,route]`；镜像 desk、route 均 confirmed |
| **t3 首事件前** | （expire(3)） | **`router (110,route) deadline=3` 到期，cause=`timeout`，查询来源 `i-query`**——journal 把该退役项挂在 `i-edge` 步骤。**这是断链前最早、且直接影响转发的资格变化。** |
| t3.0 | `i-edge` 帧 | desk 监听仍有效 → 两策略出口均 `[desk]`；`i-route[1,6)` 覆盖 t3 但无 `i-edge@route` 目击 → route `confirmed-absent`（与到期一致） |
| t4.0 | `i-down`：port=desk | desk 链路 gen0→1（down）；清除 `(110,G,desk)` 与 `(220,G,desk)` 两条成员（均 deadline=9，cause=`link-down`，trigger=`i-down`） |
| t4.1 | `i-during` 帧（110） | 110 已无监听、route 资格已过期 → 左 `unknown-flood` 出口 `[aux,leaf,route]`；右 `unknown-routers` 出口 `∅` |
| t5.0 | `i-up`：port=desk | desk gen1→2（up）；无静态资格可恢复，成员表仍空 |
| t5.1 | `i-after` 帧（110） | desk 尚未补报、route 未续查询 → 仍为未登记模式：左 `[aux,desk,leaf,route]`；右 `∅` |
| t5.2 | `i-other` 帧（220） | 220 从无查询、desk 的 220 成员已被清 → 左 `[aux,desk,lab]`；右 `∅` |
| t7.0 | `i-readmit`：desk/220 report | `(220,G,desk)` 重新 learned，deadline=16（比恢复晚 2 个刻度） |
| t7.1 | `i-vlan220` 帧（220） | `registered` → 两策略均 `[desk]`；`i-lab[5,9)` 覆盖 t7 无目击 → lab `confirmed-absent` |
| t8.0 | `i-rejoin`：desk/110 report | `(110,G,desk)` 重新 learned，deadline=17（比恢复晚 3 个刻度） |
| t8.1 | `i-clear` 帧（110） | `registered` → 两策略均 `[desk]`；`i-leaf-after[5,10)` 覆盖 t8 无目击 → leaf `confirmed-absent` |

> 说明：t0 的三条学习是资格“授予”；诊断意义上的“最早资格变化”取首个改变后续转发的状态跃迁，即 **t3 的 route 路由器资格到期**。完整 journal 退役/学习表由脚本生成在 `out/comparison.md` 第 2 节。

---

## 3. 两套策略下的首个镜像偏差与空窗恢复帧

### 3.1 基线出口总表（引擎 `Study` 结果，`out/baseline-study.json`）

| 报文 | 位置 | VLAN | 模式（左/右） | 左出口 flood | 右出口 routers |
| --- | --- | --- | --- | --- | --- |
| `i-steady` | t2.0 | 110 | registered / registered | desk、route | desk、route |
| `i-edge` | t3.0 | 110 | registered / registered | desk | desk |
| `i-during` | t4.1 | 110 | unknown-flood / unknown-routers | **aux、leaf、route** | **∅** |
| `i-after` | t5.1 | 110 | unknown-flood / unknown-routers | **aux、desk、leaf、route** | **∅** |
| `i-other` | t5.2 | 220 | unknown-flood / unknown-routers | **aux、desk、lab** | **∅** |
| `i-vlan220` | t7.1 | 220 | registered / registered | desk | desk |
| `i-clear` | t8.1 | 110 | registered / registered | desk | desk |

两策略出口集合不同的报文恰好是三个“组内无活动登记”的帧：`i-during`、`i-after`（110）、`i-other`（220）；已登记帧两侧完全一致（`snoopgauge/delta.py` 的 `changes` 基线为 3 条）。

### 3.2 原始镜像台账（`observation.windows/seen` 是原始事实）

| 窗口 | VLAN/端口 | 半开区间 | 区间内目击 |
| --- | --- | --- | --- |
| `i-leaf-before` | 110/leaf | `[1,4)`（t1–3） | 无 |
| `i-leaf-after` | 110/leaf | `[5,10)`（t5–9） | `i-after` |
| `i-route` | 110/route | `[1,6)`（t1–5） | `i-steady`(t2)、`i-during`(t4) |
| `i-desk` | 110/desk | `[1,7)`（t1–6） | `i-steady`(t2)、`i-edge`(t3)、`i-after`(t5) |
| `i-lab` | 220/lab | `[5,9)`（t5–8） | `i-other`(t5) |

7 条目击：`i-steady@desk`、`i-steady@route`、`i-edge@desk`、`i-during@route`、`i-after@desk`、`i-after@leaf`、`i-other@lab`。
注意镜像按 `(VLAN,端口)` 覆盖：`i-desk` 只是 **VLAN110** 的 desk 窗，不能用来解释 `i-other` 在 VLAN220 的 desk；`i-lab` 是 VLAN220，不解释 110 帧。

route 端口在开放窗口内的逐帧二元事实（crux）：

| 帧 | t | `i-route[1,6)` 是否覆盖 | 目击 | 左判定 | 右判定 |
| --- | --- | --- | --- | --- | --- |
| `i-steady` | 2 | 是 | 有 | `confirmed`（router 资格有效） | `confirmed` |
| `i-edge` | 3 | 是 | **无** | `confirmed-absent`（已到期，一致） | `confirmed-absent` |
| `i-during` | 4 | 是 | **有** | `confirmed`（flood 命中） | **`unexpected` 额外副本 ← 右策略首个偏差** |
| `i-after` | 5 | 是 | **无** | **`missing` 预计却未见 ← 左策略首个（唯一）偏差** | `confirmed-absent` |

### 3.3 首个有镜像支撑的预测偏差（明确答案）

判定口径来自 `snoopgauge/verdict.py:grade`：有覆盖时，预测转发+目击=`confirmed`；预测不转发+目击=`unexpected`；预测转发+无目击=`missing`；都否=`confirmed-absent`；**无覆盖=`uncovered`（证据未知，不计偏差）**。按帧位置再按端口序扫描：

- **右策略 `right`（unknown=routers）**：t2/t3 全部一致；**第一个偏差是 `i-during @ route`（t4.seq1，窗口 `i-route`）= `unexpected`**——右策略在 t4 的出口为空，原始镜像却在 route 上目击该帧。其后还有 `i-after@desk`、`i-after@leaf`、`i-other@lab` 三个 `unexpected`（完整清单见 `out/comparison.json -> baseline.deviations.right`）。
- **左策略 `left`（unknown=flood）**：t2、t3 全部一致；t4 的 `i-during@route` 是泛洪预测内的 `confirmed`，`i-during@leaf` 为 `uncovered`（不算）；**第一个偏差是 `i-after @ route`（t5.seq1，窗口 `i-route`）= `missing`**——左策略把 route 列为泛洪出口，窗口在 t5 仍覆盖却无目击。它也是左策略全录制唯一的 `missing`（自检固定）。
- 跨两套策略、按时间的**全局最早镜像偏差 = t4 的 `i-during@route`（右策略）**。

### 3.4 空窗结束后哪一帧恢复证据

leaf 的覆盖在 t4 断档：`i-leaf-before` 的 `end=4` 不含 t4，`i-leaf-after` 的 `start=5` 才开始，因此 **t4 的 `i-during@leaf` 状态是 `uncovered`**（仓库检查 `--check=incident` 断言 `port(left,'i-during','leaf')['evidence']['status']=='uncovered'`）。空窗结束后的第一个刻度 t5、第一份相关帧是 **`i-after`（t5.seq1, VLAN110）**：它命中新窗 `i-leaf-after`，且 `seen` 含 `i-after@leaf`，故左策略 `confirmed`（检查断言 `i-after@leaf == 'confirmed'`）、右策略 `unexpected`（断言）。**“恢复证据的帧”即 `i-after`（在 leaf 端口上）**；同一帧的 `i-after@desk` 也由 `i-desk` 窗目击。不能用 t5 的证据回头把 t4 缺口写成“leaf 收到/没收到 i-during”——t4 对 leaf 永远是未知。

---

## 4. 两项怀疑的单条件对照复放

对照件均为完整工作记录（含原 `left/right/observation`），可直接导入工作台或 `POST /api/study`；生成逻辑在 `diagnosis/replay_diagnosis.py`，并已通过 HTTP 复算。每个对照相对原录制**只改一个因果条件**，策略参数与原始镜像观测原样保留。

### 4.1 怀疑一：提前续上上联路由器资格（CF-A）

**单项改动**：只在事件流中增加一条 `query`（`port=route, vlan=110`，新 id），让 `RouterTable.learn` 以同一 `router_ttl=3` 刷新 `(110,route)` 期限；其余事件、策略、窗口、目击一字不动。提供两个 canonical 件和一个刻度矩阵：

- `inputs/incident.cf-a-router-renew-early.json`：续查询在 **t2.seq1**（`cf-a-q-renew-t2`，与 `i-steady@t2.seq0` 同刻但在其后）——提前于 t3 到期边界；
- `inputs/incident.cf-a-router-renew-boundary.json`：续查询在 **t3.seq1**（`cf-a-q-renew-t3`，在 `i-edge@t3.seq0` 之后）——不改变 t3 已发生的裁决，但期限 dl=6 可跨过 t4/t5；
- 矩阵另算 t1.seq0、t4.seq2（`out/comparison.md` 第 3 节）。

**边界算术（可手算复核）**：续查询位于刻度 q 时 deadline=q+3；它要在帧刻度 t 仍有效，必须躲过 `expire(t)` 的 `deadline<=t` 清除（同刻查询若排在帧之后则救不了该帧）。因此：

| 续查询位置 | deadline | 对 `i-edge`(t3) | 对 `i-during`(t4) | 对 `i-after`(t5) |
| --- | --- | --- | --- | --- |
| 原 `i-query` @t0.0 | 3 | 到期前失效，route 不出口（基线） | 无效 | 无效 |
| CF-A @t1.0 | 4 | 有效→加 route | t4 首事件前被清 | 无效 |
| CF-A @t2.1（early） | 5 | **有效→加 route** | 有效 | t5 首事件（`i-up`）前被清 |
| CF-A @t3.1（boundary） | 6 | 查询在帧之后，不影响 | 有效 | 有效（t7 才过期） |
| CF-A @t4.2 | 7 | — | 查询在 `i-during@t4.1` 之后，不影响 | 有效 |

**哪些 VLAN/端口/报文改变（引擎实测）**：

- **作用域永远只有 VLAN110、端口 route**；VLAN220 的 `i-other`/`i-vlan220` 与其余端口在任何 CF-A 位置都不变（没有 220 查询，镜像 VLAN 隔离）。
- 对**左策略 flood：所有 CF-A 位置的出口集合相对基线零变化**。原因：t4/t5 组内无监听时模式本就是 `unknown-flood`，裁决分支中泛洪先于路由器理由（`forwarding.py:29-34`），route 无论有无动态资格都在泛洪出口里；t3 的 `i-edge` 是 registered，只有 q≤2 的续期会把 route 作为 router 加回。
- 对**右策略 routers**：
  - q=t1/t2：`i-edge` 出口 `[desk] → [desk,route]`（两策略同）；用原镜像再判定，`i-edge@route` 由 `confirmed-absent` 翻成 **`missing`**——即“在 t3 前把资格续上”的反事实预测与原始窗口里 `i-edge@route` 无目击（§3.2）**直接冲突**。
  - q=t2：右策略 `i-during` 出口 `∅ → [route]`，`i-during@route` 证据 `unexpected → confirmed`（正好对上 t4 目击）；但 t5 期限恰好 dl=5 在 `i-up` 前失效，`i-after` 不变（route 仍 `confirmed-absent`）。
  - q=t3（boundary）：右策略 `i-during ∅→[route]`（`unexpected→confirmed`）**且** `i-after ∅→[route]`，后者把 `i-after@route` 从 `confirmed-absent` 翻成 **`missing`**（与 t5 窗口无目击冲突）。
  - q=t4：仅 `i-after ∅→[route]` → 新 `missing`。
- 策略差异条数：CF-A-early/boundary 下 `changes` 仍为 3（变化的帧集合不变，只是右策略在其中一帧的出口内容改变）。

**小结（怀疑一的对照含义）**：路由器资格 t3 到期是录制内确凿的控制时序事实；但“提前续上”这一单项修复在本证据集下**不能**复现 route 的目击交替：早于 t3 的续期被 `i-edge@route` 缺席否决；t3 后的续期能解释 t4 的 route 副本（仅在右策略语义下把额外副本变成路由器确认），却必然预测 t5 route 也有副本，与 `i-after@route` 缺席冲突。在与 t4 目击相容的**左泛洪**解释里，route 的 t4 副本根本不依赖路由器资格。

### 4.2 怀疑二：重连后立即补报（CF-B）

**单项改动**：把“desk 在 t5 `i-up`（seq0，链路 gen2）之后立即重新上报其断链前的既有订阅”作为唯一条件。原录制里 desk 的 110 报告迟至 t8.0 `i-rejoin`、220 报告迟至 t7.0 `i-readmit`，且 t4 down 已把旧表项清除，恢复后不会沿用。

为满足 `(tick,seq)` 全局唯一且把补报插到 `i-up` 与两个 t5 帧之间（整数 seq 无法在 0、1 之间插号），生成器把 tick5 原帧 seq 顺延并**保持原事件相对顺序与全部身份/数据**：`i-up`=(5,0) 不变；新报告占 (5,1)/(5,2)；`i-after` 由 (5,1)→**(5,3)**；`i-other` 由 (5,2)→**(5,4)**。归一化按位置排序后，原 14 事件的顺序与内容不变（脚本自检断言了 t5 原事件 id 序列）。三个变体：

- `inputs/incident.cf-b-desk-110.json`：只插 `cf-b-report-v110`（desk/110/G）；
- `inputs/incident.cf-b-desk-220.json`：只插 `cf-b-report-v220`（desk/220/G）；
- `inputs/incident.cf-b-desk-immediate.json`（canonical）：两条都插。

**哪些 VLAN/端口/报文改变（引擎实测）**：

| 变体 | 受影响 VLAN/报文 | 策略 | 出口变化 | 对照原始镜像的证据翻转 |
| --- | --- | --- | --- | --- |
| 仅 110 | VLAN110 / `i-after`（t5.1→seq3） | 左 | `[aux,desk,leaf,route] → [desk]`（模式 unknown-flood→registered；aux/leaf/route 撤，desk 理由 flood→listener） | `i-after@leaf` confirmed→**unexpected**；`i-after@route` missing→confirmed-absent；`i-after@desk` 仍 confirmed |
| 仅 110 | 同上 | 右 | `∅ → [desk]` | `i-after@desk` unexpected→**confirmed**；leaf 仍 unexpected |
| 仅 220 | VLAN220 / `i-other`（t5.2→seq4） | 左 | `[aux,desk,lab] → [desk]` | `i-other@lab` confirmed→**unexpected**；desk/aux 的 220 本就无窗（uncovered 不变） |
| 仅 220 | 同上 | 右 | `∅ → [desk]` | desk 的 220 无窗，状态不变；`i-other@lab` 仍 unexpected |
| 双 VLAN（canonical） | 110 `i-after` + 220 `i-other` | 左/右 | 两帧都收敛为 `[desk]`（左右在这两帧不再分叉） | 合并上述翻转 |

后续事件不受出口结论影响：t7 `i-readmit`、t8 `i-rejoin` 到达时把 CF-B 的即时表项（deadline 14）刷新为 deadline 16/17，journal 效果由 `learned` 变 `renewed`；`i-vlan220`、`i-clear` 仍只到 desk，窗口末态与基线一致。策略差异 `changes` 条数：基线 3 → 仅 110 补报 2（剩 `i-during`、`i-other` 分叉）→ 仅 220 补报 2（剩 `i-during`、`i-after`）→ 双补报 **1**（只剩 t4 `i-during` 的 flood-vs-routers 分叉）。

**小结（怀疑二的对照含义）**：补报迟到在录制里同样是确凿事实（重连 t5.0 → 220 补报 t7.0、110 补报 t8.0）。若重连后立即补报，IGMP 侦听状态会让 t5 两帧按“已登记组”只发监听端口 desk（与 t7/t8 稳态一致）；但**原始镜像实际在 t5 目击了 leaf（110 `i-after`）和 lab（220 `i-other`）的副本**——这些宽副本正是“补报前按未登记处理”的痕迹，与怀疑二描述的延迟自洽。反过来说，CF-B 下这些目击会变成模型的 `unexpected`，说明“立即补报”的世界与原录制镜像不相容；而 `i-after@desk` 这一目击在基线左（泛洪）和 CF-B（监听）下都成立，**单靠 desk 镜像是无法区分这两条路径的**。

### 4.3 两项怀疑对照的横向比较

| 维度 | CF-A 提前续路由器资格 | CF-B 重连后立即补报 |
| --- | --- | --- |
| 改动的条件 | 控制面查询时机（新增 1 条 route/110 query） | 下游补报时机（新增 desk 报告，1 或 2 条） |
| 影响 VLAN | 仅 110 | 110 与 220（canonical 双 VLAN） |
| 影响端口 | 仅 `route` | `desk` 加各泛洪端口：110 的 aux/leaf/route；220 的 aux/lab |
| 影响报文 | `i-edge`（仅 q≤2）、`i-during`、`i-after`，且主要在右策略 | `i-after`(110)、`i-other`(220)，两策略都变 |
| 对左策略出口集合 | 无变化（泛洪已含 route） | 两帧宽出口收敛到 desk |
| 与原始镜像的关系 | t3 前续期撞 `i-edge@route` 缺席；t3 后续期撞 `i-after@route` 缺席；仅 t4 route 目击被它解释 | 预测 desk-only，与 t5 实际目击 leaf/lab 宽副本冲突（翻成 unexpected）；desk 目击两可 |
| 能排除/支持的归因 | 支持“t4 route 副本可由路由器资格解释（仅右语义）”，但不能闭合交替图案；在左语义下该目击归泛洪 | 支持“t5 宽扇出来自补报迟到期间的未登记转发”；证明立即补报会消除 leaf/lab 副本 |

> 反事实报告里的“证据翻转”是把**原录制的镜像窗口/目击**重新挂到反事实状态上做的判定（工具 `attach_evidence` 的标准用法），用于比较证据等级；它不是反事实世界里的新镜像。真实的反事实观测需要另行采集。

---

## 5. 现有观测能支持哪些归因（边界结论）

**证据 + 引擎可以确立的（高置信，可逐条回查）：**

1. t3 边界资格到期：事件 `i-query`/`i-edge`、策略 `router_ttl=3`、规范的“deadline 恰等于刻度在首事件前失效”，加上开放窗口 `i-route[1,6)` 中 `i-edge@route` 无目击，三者一致——route 对 `i-edge` 没有副本。
2. t4 断链清表：`i-down` 事件与 journal 两条 `link-down` 退役记录；`i-during@desk` 在 `i-desk[1,7)` 覆盖下无目击，与 desk 链路 down 一致。
3. t4 leaf 是观测空洞：`i-during@leaf=uncovered`，任何把它说成“已收到”或“确认未收到”的结论都违反覆盖语义。
4. t5 恢复时刻存在宽扇出的硬目击：`i-after@desk`、`i-after@leaf`（新窗首帧）、`i-other@lab`；它们与左 flood 预测全部 `confirmed`，与右 routers 基线预测全部 `unexpected`。因此**“两套既有策略中的右策略（routers-only + 原录制时序）被镜像证据否决”**，左策略除一处外全部命中。
5. 左策略唯一硬偏差 `i-after@route=missing` 是可复核的预测-证据冲突点；它指向 t5 route 端口在真实设备上的行为与“未登记即泛洪到所有 up 端口”的模型假设不符（可能涉及录制未包含的 route 控制/链路事实或设备策略差异——本录制内没有更多事件可判）。
6. 两项怀疑对应的控制延迟都是录制中的客观事实，且 §4 的对照给出了各自独立、可复算的变化切片。

**现有观测不能确立的（交班时不要过度归因）：**

- **不能在怀疑 A 与怀疑 B 之间选定唯一根因。** 关键 t4 刻度只有 route/desk 有覆盖、leaf 断档、aux 从未镜像；t4 真实出口集合不完整。`i-during@route` 既可由基线左的泛洪解释（已 confirmed），也可由“真实路由器资格未按录制 TTL 到期/存在未录制续查询”解释（CF-A 右）。
- route 的 `t2 有 → t3 无 → t4 有 → t5 无` 交替，在本模型下没有任何单条资格时间线（含 CF-A 各位置）或单一策略能全部满足：它最接近“t3 到期后，t4 因 desk 清表触发泛洪而带上 route，t5 又因未知原因 route 未被复制”的组合故事，而 t5 route 缺席本身就是左策略的未解释偏差。
- 镜像只观测不参与预测；`left/right` 是两个候选策略而非设备实测配置。证据对策略的否决是“在 `snoopgauge-1` 规则语义下”的结论；真实设备机制按 `PROJECT_SPEC.md` 声明可能不同。
- 没有 VLAN220 的任何查询/路由器静态项，220 的宽副本只能归因于 flood 类行为或录制外事实；`pinned=[]` 是输入给定。
- 本包不修改 `snoopgauge/` 产品代码，全部结论可由原文件 + `diagnosis/` 再生；`python3 -m compileall -q snoopgauge` 与 `.project-runtime.json` 列出的全部 16 项 `--check`（含 `incident`、`web`）已实测通过，诊断脚本另有 21 项自检。

---

## 6. 下次复现的一次加测建议（空窗刻度 × 原先无镜像端口）

**约束复述**：同样时序下，空窗所在刻度是 **t4**（帧 `i-during`，VLAN110）；只允许在**一个原先没有任何镜像窗口的端口**多取一次观测。原窗口目标端口只有 leaf/route/desk（110）和 lab（220，且不在 110）；VLAN110 内从无镜像的端口是 **`aux` 与 `inject`**。

**建议选择：`aux`（VLAN110）**，在 t4 加一扇仅覆盖该刻度的窗口并登记这一次捕获结果，例如：

```json
{ "id": "tap-aux-gap-t4", "vlan": 110, "port": "aux", "start": 4, "end": 5 }
```

若捕获到 `i-during` 则在 `observation.seen` 加 `{"frame":"i-during","port":"aux"}`（该条天然满足“目击必须在覆盖内”校验）。选 aux 而非其他的理由：

- **`inject` 无判别力**：它是 `i-during` 的入口端口，帧事件本身（`kind=frame, port=inject, tick=4`）就是入口记录；在入口加镜像只会按模型 `ingress→forward=False` 把目击判成 `unexpected`，对 A/B 两怀疑和 L/R 策略都不增加区分度。
- **`leaf` 虽正是缺口端口，但不符合“原先没有镜像”**：它已有 `i-leaf-before/i-leaf-after` 两扇窗；且题目限定只能选一个原无镜像端口，规则上不能用这次机会直接填 leaf 的洞（若不受此限，补 leaf@t4 才是填洞的第一选择）。
- **`aux` 是 t4 各候选解释的分叉点**：基线左预测 `aux∈{aux,leaf,route}` 泛洪出口；基线右预测 aux 不转发；CF-A+右 的路由器-only 情景 t4 出口只有 `{route}`（aux 不转发）；CF-B 作用在 t5，对 t4 无影响。

**一次观测的判别决策表（两种结果分别能排除/缩小什么）：**

| `i-during@aux` 结果 | 与哪些模型预测相容 | 能排除什么 | 仍不能排除/只能缩小 |
| --- | --- | --- | --- |
| **目击到（seen）** | 左基线 flood（aux 预测转发，与已确认的 route 一起构成至少两个下游副本）；左+CF-A 仍 flood | 排除“t4 仅路由器端口交付 `{route}`”的路由器-only 机制（即排除怀疑一的**单独**解释，也进一步否定右基线）；支持“desk 清表后组未登记→VLAN 泛洪”，把 t4@route 副本归为泛洪而非资格续命 | leaf@t4 仍在缺口内（泛洪集合里的 leaf 未闭环）；不能解释 t5 `i-after@route` 缺席；不能区分真实设备是 flood 还是“flood+其他” |
| **确认无副本（窗内无目击）** | 右+CF-A(t3 类) 的 t4 出口 `{route}`（route 已目击、desk 已确认未到、aux 确认未到） | 对左基线 flood 在 t4 新增一个 `missing`，**否定纯泛洪预测**；把 t4 已证副本集合缩小到 `{route}`，证据天平推向“上联路由器资格在真实路径上有效/被续期”（怀疑 A），机制范围缩到路由器定向交付 | leaf@t4 仍是未知缺口，无法排除“泛洪也发了 leaf”的混合行为；一次观测无法判定 t5 route 缺席与怀疑 B；**只能缩小范围，不能单独定案** |

**若未来能争取到更多观测**（超出本题一次限额），性价比顺序：① 补 **leaf@t4** 单刻度窗直接闭合空窗（验证左 t4 泛洪集合 `{aux,leaf,route}` 的最后一块）；② 给 **route 加 t2–t6 连续镜像 + 路由器查询/报告事件日志**，才能闭合 `t3无/t4有/t5无` 的交替图案并直接检验怀疑一；③ 在 t5 对 aux 或 desk 的 VLAN220 侧加窗，分解 CF-B 的两 VLAN 收敛。

---

## 7. 交班复核清单（从报文、事件、原始镜像窗口逐项核对）

1. 打开 `examples/incident.json`：核对 14 条事件的 `(tick,seq)` 顺序、`i-query`(t0,route,110) 的 `router_ttl=3`（在 `left/right` 策略块）、`i-down`(t4.0)/`i-up`(t5.0)/`i-readmit`(t7,220)/`i-rejoin`(t8,110)。
2. 跑 `python3 -m snoopgauge --check=incident`，应输出 `工作流通过 · incident`（内含 `i-during@leaf=uncovered`、`i-after@leaf` 左 confirmed/右 unexpected、`i-clear` 时 desk 成员来源=`i-rejoin` 三条硬断言）。
3. 跑 `python3 -I diagnosis/replay_diagnosis.py`，应见 `共 21 项自检全部通过`；查看 `out/self-check.txt` 与 `out/comparison.md`。
4. 在工作台分别导入 `diagnosis/inputs/incident.base.json` 与三个 canonical 对照件，切到「策略对照」看 `changes` 条数（基线 3 → CF-A 仍 3 但右策略 route 内容变 → CF-B 双补报 1），点 `i-during/i-after/i-other` 逐端口看理由与证据状态，与 `out/comparison.md` 表格一致。
5. 用 `POST /api/verify` 复核 `out/receipts/*.receipt.json`，四份均 `valid=true` 且 fingerprint 与本文 §1 一致；或在网页点「导出凭据」对当前输入生成新凭据比对。
6. 按 §6 决定下次加测 `aux@t4`；把新窗口/目击并入录制后重跑本脚本（脚本不覆盖 `examples/incident.json`；建议另存为 `examples/incident-recurrence-aux.json` 并在本包追加对照）。
7. 本包为纯新增 `diagnosis/` 目录并在根 `README.md` 加了交班入口指针，未改动 `snoopgauge/` 产品代码与 `examples/incident.json`；`python3 -m compileall -q snoopgauge` 与全部 16 项 `--check` 已实测通过。

## 附：本包产物

```
diagnosis/
├── HANDOFF.md                         # 本结论
├── README.md                          # 入口与文件地图
├── replay_diagnosis.py               # 生成/比对/自检/凭据（唯一事实来源，stdlib + snoopgauge）
├── replay.sh                          # 一键复放包装
├── inputs/
│   ├── incident.base.json                         # 原工作记录同内容副本
│   ├── incident.cf-a-router-renew-early.json     # 怀疑一 canonical：t2.seq1 加续查询
│   ├── incident.cf-a-router-renew-boundary.json  # 怀疑一边界变体：t3.seq1 加续查询
│   ├── incident.cf-b-desk-110.json                # 怀疑二单 VLAN 分解（110）
│   ├── incident.cf-b-desk-220.json                # 怀疑二单 VLAN 分解（220）
│   └── incident.cf-b-desk-immediate.json          # 怀疑二 canonical：t5 立即补 110+220
└── out/
    ├── comparison.md                  # 自动生成的完整台账与矩阵（42 行逐端口证据表等）
    ├── comparison.json                # 结构化差异/偏差/自检
    ├── self-check.txt                 # 21 项 PASS
    ├── baseline-study.json            # 基线双策略完整 study
    ├── cf_a_early-study.json / cf_a_boundary-study.json
    ├── cf_b_110-study.json / cf_b_220-study.json / cf_b_full-study.json
    └── receipts/*.receipt.json         # 4 份 snoopgauge-1 凭据（已 verify）
```

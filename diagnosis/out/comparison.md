# incident 交班诊断 · 自动生成对照报告

由 `diagnosis/replay_diagnosis.py` 基于规则版本 `snoopgauge-1` 生成；所有数字均可由脚本或 HTTP 接口复算。

## 1. 原录制与两套策略的基线裁决

- 规则版本：`snoopgauge-1`；录制：`examples/incident.json`（雾梁楼 · 恢复窗口镜像摘录，ticks=13）
- 左策略 `left`：member_ttl=9 / router_ttl=3 / withdraw_wait=3 / unknown=**flood** / pinned=[]
- 右策略 `right`：同计时器，unknown=**routers** / pinned=[]；两侧均从同一录制冷启动。

| 报文 | 位置 | VLAN | 左模式 | 右模式 | 左出口 | 右出口 |
| --- | --- | --- | --- | --- | --- | --- |
| i-steady | t2.0 | 110 | registered | registered | desk、route | desk、route |
| i-edge | t3.0 | 110 | registered | registered | desk | desk |
| i-during | t4.1 | 110 | unknown-flood | unknown-routers | aux、leaf、route | ∅ |
| i-after | t5.1 | 110 | unknown-flood | unknown-routers | aux、desk、leaf、route | ∅ |
| i-other | t5.2 | 220 | unknown-flood | unknown-routers | aux、desk、lab | ∅ |
| i-vlan220 | t7.1 | 220 | registered | registered | desk | desk |
| i-clear | t8.1 | 110 | registered | registered | desk | desk |

### 1.1 逐端口：转发理由 × 镜像证据（覆盖窗口为半开 [start,end)）

| 报文 | 刻度 | 端口 | L转发 | L理由 | L证据 | R转发 | R理由 | R证据 | 命中窗口 | 目击 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| i-steady | t2 | aux | 否 | pruned | uncovered | 否 | pruned | uncovered | — | — |
| i-steady | t2 | desk | 是 | listener | confirmed | 是 | listener | confirmed | i-desk | 目击 |
| i-steady | t2 | inject | 否 | ingress | uncovered | 否 | ingress | uncovered | — | — |
| i-steady | t2 | lab | 否 | other-vlan | uncovered | 否 | other-vlan | uncovered | — | — |
| i-steady | t2 | leaf | 否 | pruned | confirmed-absent | 否 | pruned | confirmed-absent | i-leaf-before | 窗内无目击 |
| i-steady | t2 | route | 是 | router | confirmed | 是 | router | confirmed | i-route | 目击 |
| i-edge | t3 | aux | 否 | pruned | uncovered | 否 | pruned | uncovered | — | — |
| i-edge | t3 | desk | 是 | listener | confirmed | 是 | listener | confirmed | i-desk | 目击 |
| i-edge | t3 | inject | 否 | ingress | uncovered | 否 | ingress | uncovered | — | — |
| i-edge | t3 | lab | 否 | other-vlan | uncovered | 否 | other-vlan | uncovered | — | — |
| i-edge | t3 | leaf | 否 | pruned | confirmed-absent | 否 | pruned | confirmed-absent | i-leaf-before | 窗内无目击 |
| i-edge | t3 | route | 否 | pruned | confirmed-absent | 否 | pruned | confirmed-absent | i-route | 窗内无目击 |
| i-during | t4 | aux | 是 | unknown-flood | uncovered | 否 | pruned | uncovered | — | — |
| i-during | t4 | desk | 否 | port-down | confirmed-absent | 否 | port-down | confirmed-absent | i-desk | 窗内无目击 |
| i-during | t4 | inject | 否 | ingress | uncovered | 否 | ingress | uncovered | — | — |
| i-during | t4 | lab | 否 | other-vlan | uncovered | 否 | other-vlan | uncovered | — | — |
| i-during | t4 | leaf | 是 | unknown-flood | uncovered | 否 | pruned | uncovered | — | — |
| i-during | t4 | route | 是 | unknown-flood | confirmed | 否 | pruned | unexpected | i-route | 目击 |
| i-after | t5 | aux | 是 | unknown-flood | uncovered | 否 | pruned | uncovered | — | — |
| i-after | t5 | desk | 是 | unknown-flood | confirmed | 否 | pruned | unexpected | i-desk | 目击 |
| i-after | t5 | inject | 否 | ingress | uncovered | 否 | ingress | uncovered | — | — |
| i-after | t5 | lab | 否 | other-vlan | uncovered | 否 | other-vlan | uncovered | — | — |
| i-after | t5 | leaf | 是 | unknown-flood | confirmed | 否 | pruned | unexpected | i-leaf-after | 目击 |
| i-after | t5 | route | 是 | unknown-flood | missing | 否 | pruned | confirmed-absent | i-route | 窗内无目击 |
| i-other | t5 | aux | 是 | unknown-flood | uncovered | 否 | pruned | uncovered | — | — |
| i-other | t5 | desk | 是 | unknown-flood | uncovered | 否 | pruned | uncovered | — | — |
| i-other | t5 | inject | 否 | ingress | uncovered | 否 | ingress | uncovered | — | — |
| i-other | t5 | lab | 是 | unknown-flood | confirmed | 否 | pruned | unexpected | i-lab | 目击 |
| i-other | t5 | leaf | 否 | other-vlan | uncovered | 否 | other-vlan | uncovered | — | — |
| i-other | t5 | route | 否 | other-vlan | uncovered | 否 | other-vlan | uncovered | — | — |
| i-vlan220 | t7 | aux | 否 | pruned | uncovered | 否 | pruned | uncovered | — | — |
| i-vlan220 | t7 | desk | 是 | listener | uncovered | 是 | listener | uncovered | — | — |
| i-vlan220 | t7 | inject | 否 | ingress | uncovered | 否 | ingress | uncovered | — | — |
| i-vlan220 | t7 | lab | 否 | pruned | confirmed-absent | 否 | pruned | confirmed-absent | i-lab | 窗内无目击 |
| i-vlan220 | t7 | leaf | 否 | other-vlan | uncovered | 否 | other-vlan | uncovered | — | — |
| i-vlan220 | t7 | route | 否 | other-vlan | uncovered | 否 | other-vlan | uncovered | — | — |
| i-clear | t8 | aux | 否 | pruned | uncovered | 否 | pruned | uncovered | — | — |
| i-clear | t8 | desk | 是 | listener | uncovered | 是 | listener | uncovered | — | — |
| i-clear | t8 | inject | 否 | ingress | uncovered | 否 | ingress | uncovered | — | — |
| i-clear | t8 | lab | 否 | other-vlan | uncovered | 否 | other-vlan | uncovered | — | — |
| i-clear | t8 | leaf | 否 | pruned | confirmed-absent | 否 | pruned | confirmed-absent | i-leaf-after | 窗内无目击 |
| i-clear | t8 | route | 否 | pruned | uncovered | 否 | pruned | uncovered | — | — |

### 1.2 原始镜像窗口与目击（交班核对的原始事实）

| 窗口 | VLAN | 端口 | 区间 | 落在本窗口内的目击帧 |
| --- | --- | --- | --- | --- |
| i-leaf-before | 110 | leaf | [1,4) | （无目击记录） |
| i-leaf-after | 110 | leaf | [5,10) | i-after |
| i-route | 110 | route | [1,6) | i-steady；i-during |
| i-desk | 110 | desk | [1,7) | i-steady；i-edge；i-after |
| i-lab | 220 | lab | [5,9) | i-other |

目击清单（`observation.seen`，每条都通过“必须在覆盖内”校验）：

`i-steady@desk`、`i-steady@route`、`i-edge@desk`、`i-during@route`、`i-after@desk`、`i-after@leaf`、`i-other@lab`

## 2. 资格变化时间线（引擎 journal 事实）

| 位置 | 事件 | journal 效果 | 资格变化 |
| --- | --- | --- | --- |
| t0.0 | i-query | router-learned | query port=route vlan=110 |
| t0.1 | i-main-report | learned | report port=desk vlan=110 group=239.4.10.9 |
| t0.2 | i-other-report | learned | report port=desk vlan=220 group=239.4.10.9 |
| t3.0 | i-edge | retired | 到期失效 router (110,route) deadline=3 来源查询=i-query （在事件 i-edge 当刻首事件前） |
| t4.0 | i-down | retired | 链路清表 member (110,239.4.10.9,desk) deadline=9 触发=i-down |
| t4.0 | i-down | retired | 链路清表 member (220,239.4.10.9,desk) deadline=9 触发=i-down |
| t7.0 | i-readmit | learned | report port=desk vlan=220 group=239.4.10.9 |
| t8.0 | i-rejoin | learned | report port=desk vlan=110 group=239.4.10.9 |

## 3. CF-A 对照矩阵：提前续上上联（route/110）路由器资格

### CF-A-@t1.seq0

- 单项改动：在原事件流中仅增加一条 query(id 见输入)：port=route, vlan=110；策略与镜像观测不变
- **left · unknown=flood（泛洪）**：
  - `i-edge`（t3 VLAN110）模式 registered → registered；出口 desk → desk、route
    - 端口 `route`；转发 False→True；理由 pruned→router；证据 confirmed-absent→missing
- **right · unknown=routers（仅路由器）**：
  - `i-edge`（t3 VLAN110）模式 registered → registered；出口 desk → desk、route
    - 端口 `route`；转发 False→True；理由 pruned→router；证据 confirmed-absent→missing

### CF-A-@t2.seq1（canonical early）

- 单项改动：在原事件流中仅增加一条 query(id 见输入)：port=route, vlan=110；策略与镜像观测不变
- **left · unknown=flood（泛洪）**：
  - `i-edge`（t3 VLAN110）模式 registered → registered；出口 desk → desk、route
    - 端口 `route`；转发 False→True；理由 pruned→router；证据 confirmed-absent→missing
- **right · unknown=routers（仅路由器）**：
  - `i-edge`（t3 VLAN110）模式 registered → registered；出口 desk → desk、route
    - 端口 `route`；转发 False→True；理由 pruned→router；证据 confirmed-absent→missing
  - `i-during`（t4 VLAN110）模式 unknown-routers → unknown-routers；出口 ∅ → route
    - 端口 `route`；转发 False→True；理由 pruned→router；证据 unexpected→confirmed

### CF-A-@t3.seq1（canonical boundary）

- 单项改动：在原事件流中仅增加一条 query(id 见输入)：port=route, vlan=110；策略与镜像观测不变
- **left · unknown=flood（泛洪）**：出口集合、模式、证据判定均无变化。
- **right · unknown=routers（仅路由器）**：
  - `i-during`（t4 VLAN110）模式 unknown-routers → unknown-routers；出口 ∅ → route
    - 端口 `route`；转发 False→True；理由 pruned→router；证据 unexpected→confirmed
  - `i-after`（t5 VLAN110）模式 unknown-routers → unknown-routers；出口 ∅ → route
    - 端口 `route`；转发 False→True；理由 pruned→router；证据 confirmed-absent→missing

### CF-A-@t4.seq2

- 单项改动：在原事件流中仅增加一条 query(id 见输入)：port=route, vlan=110；策略与镜像观测不变
- **left · unknown=flood（泛洪）**：出口集合、模式、证据判定均无变化。
- **right · unknown=routers（仅路由器）**：
  - `i-after`（t5 VLAN110）模式 unknown-routers → unknown-routers；出口 ∅ → route
    - 端口 `route`；转发 False→True；理由 pruned→router；证据 confirmed-absent→missing

## 4. CF-B 对照矩阵：重连后立即补报 desk

### CF-B 仅 VLAN110

- 单项改动：仅插入 desk/110 report（tick5，i-up 之后、帧之前），tick5 帧 seq 顺延
- **left · unknown=flood（泛洪）**：
  - `i-after`（t5 VLAN110）模式 unknown-flood → registered；出口 aux、desk、leaf、route → desk
    - 端口 `aux`；转发 True→False；理由 unknown-flood→pruned
    - 端口 `desk`；理由 unknown-flood→listener
    - 端口 `leaf`；转发 True→False；理由 unknown-flood→pruned；证据 confirmed→unexpected
    - 端口 `route`；转发 True→False；理由 unknown-flood→pruned；证据 missing→confirmed-absent
- **right · unknown=routers（仅路由器）**：
  - `i-after`（t5 VLAN110）模式 unknown-routers → registered；出口 ∅ → desk
    - 端口 `desk`；转发 False→True；理由 pruned→listener；证据 unexpected→confirmed

### CF-B 仅 VLAN220

- 单项改动：仅插入 desk/220 report（tick5），tick5 帧 seq 顺延
- **left · unknown=flood（泛洪）**：
  - `i-other`（t5 VLAN220）模式 unknown-flood → registered；出口 aux、desk、lab → desk
    - 端口 `aux`；转发 True→False；理由 unknown-flood→pruned
    - 端口 `desk`；理由 unknown-flood→listener
    - 端口 `lab`；转发 True→False；理由 unknown-flood→pruned；证据 confirmed→unexpected
- **right · unknown=routers（仅路由器）**：
  - `i-other`（t5 VLAN220）模式 unknown-routers → registered；出口 ∅ → desk
    - 端口 `desk`；转发 False→True；理由 pruned→listener

### CF-B 两 VLAN（canonical）

- 单项改动：插入 desk/110 与 desk/220 两条 report（tick5），tick5 帧 seq 顺延
- **left · unknown=flood（泛洪）**：
  - `i-after`（t5 VLAN110）模式 unknown-flood → registered；出口 aux、desk、leaf、route → desk
    - 端口 `aux`；转发 True→False；理由 unknown-flood→pruned
    - 端口 `desk`；理由 unknown-flood→listener
    - 端口 `leaf`；转发 True→False；理由 unknown-flood→pruned；证据 confirmed→unexpected
    - 端口 `route`；转发 True→False；理由 unknown-flood→pruned；证据 missing→confirmed-absent
  - `i-other`（t5 VLAN220）模式 unknown-flood → registered；出口 aux、desk、lab → desk
    - 端口 `aux`；转发 True→False；理由 unknown-flood→pruned
    - 端口 `desk`；理由 unknown-flood→listener
    - 端口 `lab`；转发 True→False；理由 unknown-flood→pruned；证据 confirmed→unexpected
- **right · unknown=routers（仅路由器）**：
  - `i-after`（t5 VLAN110）模式 unknown-routers → registered；出口 ∅ → desk
    - 端口 `desk`；转发 False→True；理由 pruned→listener；证据 unexpected→confirmed
  - `i-other`（t5 VLAN220）模式 unknown-routers → registered；出口 ∅ → desk
    - 端口 `desk`；转发 False→True；理由 pruned→listener

## 5. 内置事实自检

| 自检项 | 结果 | 明细 |
| --- | --- | --- |
| 基线左策略出口 | 通过 | {"i-steady": ["desk", "route"], "i-edge": ["desk"], "i-during": ["aux", "leaf", "route"], "i-after": ["aux", "desk", "leaf", "route"], "i-other": ["aux", "desk", "lab"], "i-vlan220": ["desk"], "i-clear": ["desk"]} |
| 基线右策略出口 | 通过 | {"i-steady": ["desk", "route"], "i-edge": ["desk"], "i-during": [], "i-after": [], "i-other": [], "i-vlan220": ["desk"], "i-clear": ["desk"]} |
| 最早资格变化=route 路由器资格 t3 到期 | 通过 | {"table": "router", "cause": "timeout", "vlan": 110, "port": "route", "deadline": 3, "query": "i-query", "group": null} |
| 左策略首个镜像偏差=i-after@route missing(t5) | 通过 | [{"frame": "i-after", "tick": 5, "seq": 1, "vlan": 110, "port": "route", "status": "missing", "label": "预计却未见", "windows": ["i-route"], "seen": false, "predicted": true, "reason": "unknown-flood"}] |
| 右策略首个镜像偏差=i-during@route unexpected(t4) | 通过 | [{"frame": "i-during", "tick": 4, "seq": 1, "vlan": 110, "port": "route", "status": "unexpected", "label": "额外副本", "windows": ["i-route"], "seen": true, "predicted": false, "reason": "pruned"}, {"frame": "i-after", "tick": 5, "seq": 1, "vlan": 110, "port": "desk", "status": "unexpected", "label": "额外副本", "windows": ["i-desk"], "seen": true, "predicted": false, "reason": "pruned"}, {"frame": "i-after", "tick": 5, "seq": 1, "vlan": 110, "port": "leaf", "status": "unexpected", "label": "额外副本", "windows": ["i-leaf-after"], "seen": true, "predicted": false, "reason": "pruned"}, {"frame": "i-other", "tick": 5, "seq": 2, "vlan": 220, "port": "lab", "status": "unexpected", "label": "额外副本", "windows": ["i-lab"], "seen": true, "predicted": false, "reason": "pruned"}] |
| 左策略全部偏差仅 i-after@route missing | 通过 | [{"frame": "i-after", "tick": 5, "seq": 1, "vlan": 110, "port": "route", "status": "missing", "label": "预计却未见", "windows": ["i-route"], "seen": false, "predicted": true, "reason": "unknown-flood"}] |
| 空窗刻度 i-during 的 leaf 未覆盖 | 通过 |  |
| 空窗结束后 i-after@leaf 左策略 confirmed 且命中 i-leaf-after | 通过 |  |
| i-after@leaf 在右策略为 unexpected | 通过 |  |
| t4 可新增观测的无镜像下游端口只有 aux | 通过 | ["aux"] |
| CF-A(t2 续查询) 两策略 i-edge 均增 route | 通过 |  |
| CF-A(t3 续查询) 左策略出口集合不变 | 通过 |  |
| CF-A(t3 续查询) 右策略 i-during/i-after 增 route | 通过 | {"i-during": [[], ["route"]], "i-after": [[], ["route"]]} |
| CF-B 全补报 left: i-after/i-other 收敛到 desk | 通过 | {"i-after": [["aux", "desk", "leaf", "route"], ["desk"]], "i-other": [["aux", "desk", "lab"], ["desk"]]} |
| CF-B 全补报 right: i-after/i-other 收敛到 desk | 通过 | {"i-after": [[], ["desk"]], "i-other": [[], ["desk"]]} |
| CF-B 仅 VLAN110 只改 i-after | 通过 |  |
| CF-B 仅 VLAN220 只改 i-other | 通过 |  |
| 凭据可复算 incident.base | 通过 | 4f432b86ece771ccaac222d8dd056a30bb1f4a6ca9625d8da5d9a8a8b64a5cbe |
| 凭据可复算 cf-a-router-renew-early | 通过 | b58404dbd89619acaac20ce60c33ef079255597ee0212af3671ef3c362de0df0 |
| 凭据可复算 cf-a-router-renew-boundary | 通过 | 668e26f6dc15ebb5d05aaa8f20686170766e635bd35a4309766153e0bb003e17 |
| 凭据可复算 cf-b-desk-immediate | 通过 | 65e0cd2b2483f8ad624b7750a99c32c2c31888386ed6aca4a1923be18012f81b |


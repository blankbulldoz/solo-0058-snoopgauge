# 同刻换序回归核对族（ordering_lab）

> 目标：上线前专门排查一类**被窗口末态掩盖的回归**——一个物理口跨两个 VLAN，
> 动态状态恰好在某刻度到期，同一刻又挤着报告、查询、断开与恢复。只看最后一张
> 表项，无法发现“某包在重连瞬间被误投/漏投”或“到期失效被记成断链清表”。
>
> 本目录从 [`../examples/boundary.json`](../examples/boundary.json) 派生一小族
> 录制，固定刻度前状态与同刻事件集合，枚举录制规则允许的**全部合法顺序**，
> 用一条独立于服务实现的规则预言机，经**正常 HTTP 服务入口**核对两个 VLAN 的
> 逐包出口、逐端口原因与每一条清退原因。

## 一条命令

在仓库根目录 `/workspace` 下：

```bash
python3 -m ordering_lab
```

约 10 秒完成：3 份勾选录制的归一化校验、`examples/boundary.json` 来源锚点、
**7! = 5040 个合法同刻顺序**的 HTTP 全量回放与逐字段比对、同末态异中途对、
无事件间隔的到期/挂载刻度核对。退出码：`0` 全过；`1` 发现顺序/报文/表项差异
或契约断言失败；`2` 服务或环境异常。失败时打印可定位信息并写出
`ordering_lab/out/failure.json`（含具体顺序排列、`seq` 分配、出错报文/端口/
清退行、发出的完整录制与双方读数）。

族定义变更后重新生成勾选录制：

```bash
python3 -m ordering_lab.build_recordings
```

机器可读全量证据在 `ordering_lab/out/order-matrix.json`（5040 行逐序记录、
72 个等价类、取值域、代表对、间隔核对；`out/` 已被 `.gitignore` 忽略）。

---

## 1. 派生录制清单与谱系

三份录制都是与 `boundary.json` 同信封的完整工作记录（`recording/left/right/
observation`），可直接 `POST /api/study`，也可在浏览器「编辑 / 导入」打开。

| 文件 | 角色 | 事件数 | 说明 |
| --- | --- | --- | --- |
| `recordings/oc-collision.json` | 碰撞族**顺序 A**（规范边界式次序，矩阵 #0） | 16 | 完整族模板；runner 以它为模板枚举全部排列 |
| `recordings/oc-pair-b.json` | 碰撞族**顺序 B**（与 A 同末态、异中途） | 16 | 题目要求的代表对另一端（矩阵 #864） |
| `recordings/oc-gap.json` | 无事件间隔时钟录制 | 7 | 真实到期刻度 vs 日志挂载刻度 |

派生时**原样继承** boundary 的拓扑与策略：

- 6 个物理口 `inject / desk / leaf / route / aux / lab`，初态均 `up`；
- VLAN 110 = `{inject, desk, leaf, route, aux}`；VLAN 220 = `{inject, desk, aux, lab}`；
  **`desk` 正是跨两个 VLAN 的那个物理口**，与 boundary 的 `b-report`(110) /
  `b-report-other`(220) / `b-link-down`(desk) 同一设计；
- 策略沿用 boundary 的 `left = right`：`member_ttl=4`、`router_ttl=4`、
  `withdraw_wait=2`、`unknown="routers"`、`pinned=[]`；
- 镜像观察置空（换序问题与镜像证据正交；镜像判定由仓库自带
  `python3 -m snoopgauge --check=observation` 覆盖）。

与 boundary 的对应关系：boundary 刻度 4 的 7 个同刻事件
（`b-deadline / b-return / b-learn-router / b-after / b-link-down / b-link-up /
b-recovered`）被抽象为族核心的 7 个事件；boundary 刻度 0 的三条到期前态与
刻度 2 的离开被保留为固定前态，并为 VLAN 220 补了同构的报告/查询/碰撞包，
使两个 VLAN 在同一刻都有可核对的逐包读数。boundary 原文件本身仍由 runner
经 HTTP 回放并核对来源锚点（见 §6）。

## 2. 固定的刻度前状态（所有顺序变体完全相同）

录制长度 `ticks=9`（刻度域 `[0,9)`，窗口末态在 tick 8）。进入关键刻度 4 之前：

| 刻度 | seq | 事件 id | 事件 | 产生的状态（按规则推导） | 真实期限 |
| --- | --- | --- | --- | --- | --- |
| 0 | 0 | `oc-r110-init` | report `desk` / VLAN110 / `239.4.10.9` | 监听项 `(110,G1,desk)`，report 来源 `oc-r110-init` | `0+4 = 4` |
| 0 | 1 | `oc-q110-init` | query `route` / VLAN110 | 路由器发现 `(110,route)`，query 来源 `oc-q110-init` | `4` |
| 0 | 2 | `oc-r220-init` | report `desk` / VLAN220 / `239.4.20.9` | 监听项 `(220,G2,desk)` | `4` |
| 0 | 3 | `oc-q220-init` | query `aux` / VLAN220 | 路由器发现 `(220,aux)` | `4` |
| 2 | 0 | `oc-w110` | withdraw `desk` / 110 / G1 | 期限缩到 `min(4, 2+2)=4`，挂离开来源 `oc-w110`，状态 `waiting`（不延长） | `4` |
| 3 | 0 | `oc-f-pre-110` | frame `inject`→110/G1 | 碰撞前基线读数：`registered`，出口 **`['desk','route']`** | — |
| 3 | 1 | `oc-f-pre-220` | frame `inject`→220/G2 | 碰撞前基线读数：`registered`，出口 **`['aux','desk']`**（按端口字典序） | — |
| 5 | 0/1 | `oc-f-end-110` / `oc-f-end-220` | 固定落定探针 | 读取 7 个同刻事件全部应用后的稳定状态 | — |

关键刻度 **tick 4 的同刻事件集合**（内容、 id、端口、VLAN、组固定；只有 `seq`
可变）：

| 核心 id | 类型 | 端口/VLAN | 在换序中的作用 |
| --- | --- | --- | --- |
| `oc-f-110` | frame | inject / 110 / G1 | VLAN110 碰撞数据报，位置决定它看到失效前态之后的哪一段 |
| `oc-f-220` | frame | inject / 220 / G2 | VLAN220 碰撞数据报 |
| `oc-r110` | report | desk / 110 / G1 | 到期后重新获取 desk 的 110 动态监听（新期限 `4+4=8`） |
| `oc-q110` | query | route / 110 | 重新发现 110 路由器端口（新期限 8） |
| `oc-q220` | query | aux / 220 | 重新发现 220 路由器端口（新期限 8） |
| `oc-down` | down | desk | 断开：代次 +1，清除 desk 在**所有 VLAN** 的动态监听/路由器 |
| `oc-up` | up | desk | 恢复：代次 +1；静态资格外的动态表项**不自动恢复** |

## 3. 合法顺序空间与覆盖方式

录制规则（README「时间、身份与状态」、`recording.py`/`events.py`）：事件由唯一
`id` 和唯一 `(tick, seq)` 标识；归一化后按 `(tick, seq)` 升序处理；JSON 数组
顺序不影响结果（仓库 `--check=normalize` 会反转数组并要求归一化结果相同）。

因此对 tick 4 的 7 个核心事件，给它们分配互不相同的 `seq = 0..6` 的**每一种
排列都是合法录制**，共 `7! = 5040` 个顺序。runner 对每个排列：

1. 以 `recordings/oc-collision.json` 为模板，深拷贝后重写 7 个核心事件的 `seq`
   （其余事件的 tick/seq 不动，`(tick,seq)` 仍唯一）；
2. 经真实 HTTP `POST /api/study` 回放（服务由 `snoopgauge.server.create_server(0)`
   在临时回环端口启动，与 `snoopgauge/checks.py` 的生产入口检查同一模式）；
3. 用独立预言机对同一顺序预测，逐字段比对；
4. 记录该顺序的关键读数签名与 `oracle_match`。

**这是对“这组录制声明的全部合法顺序”的完整枚举，不是代表抽样。** 5040 个顺序
在报告中归并为 **72 个读数等价类**（签名 = 两个碰撞包出口与 desk 原因、两个
tick5 探针出口、desk 末态链路），每个类都有示例顺序写入
`order-matrix.json` 的 `classes`。勾选的 A/B 两个文件就是该空间中一对满足题目
条件的具体顺序，可单独导入服务或浏览器复看。

## 4. 预期从录制规则独立得出（非快照、非自证）

`ordering_lab/oracle.py` 是只依据文档规则手写的紧凑参考模型，**不 import
`snoopgauge`**：它独立实现刻度首事件前的 `deadline <= tick` 失效、`(tick,seq)`
应用、up/down 幂等与代次、down 跨 VLAN 清表、断链期间控制消息忽略、报告/离开
期限语义、query 学习、逐端口裁决与 closing 的 `ticks-1` 再失效。

核对是两层：

- **全量差分**：5040 序 × 每序全部 6 个数据报 × 6 个端口的 `(forward, reason)`、
  每个 journal 步骤的 `tick/seq/effect` 与**完整清退行**（含
  `report/withdrawal/state/query/at/trigger/deadline/cause`）、closing 的链路
  代次/监听表/路由器表/清退行，全部逐字段比较。当前服务结果
  **5040/5040 与预言机一致**。
- **手推契约常量**（`verify.py` 中的 `EXPECTED_T4_TIMEOUT`、
  `EXPECTED_DOMAINS`、`BOUNDARY_ANCHORS`、`GAP_EXPECTED`）：把人工按规则推导
  的不变元组与取值域直接写死为断言，不经过任何实现输出。即使参考模型与服务
  共享某种理解偏差，这些常量仍锚定规则文本；变异实验（§8）证明整条链路能
  对真实代码回归报红并定位。

## 5. 哪些逐包出口与读数**应该随顺序变化**

以下取值域由规则推导，并在 5040 序的服务实测中**恰好**出现（分布计数来自
`order-matrix.json`，可复算）：

| 读数坐标 | 随顺序出现的取值（次数 / 5040） | 顺序机制 |
| --- | --- | --- |
| `oc-f-110.egress` | `[]` 2058；`['route']` 1932；`['desk']` 462；`['desk','route']` 588 | 该包在排列中的位置决定它前面已发生：到期失效恒在 tick 首事件前完成；desk 监听是否已被 `oc-r110` 重新学到且链路 up、route 路由器是否已被 `oc-q110` 学到、desk 是否正处于 down→up 窗口 |
| `oc-f-110` 端口 `desk` | `(False,'pruned')` / `(False,'port-down')` / `(True,'listener')` | 无监听且链路 up→pruned；包落在 D 之后 U 之前（或 U 先于 D 的倒置序中 D 之后）→port-down；R 在链路 up 时先于本包→listener |
| `oc-f-110` 端口 `route` | `(False,'pruned')` / `(True,'router')` | 仅当 `oc-q110` 排在本包之前（route 口从不 flap，旧 dl4 已在刻度首被失效） |
| `oc-f-110.mode` | `unknown-routers` / `registered` | 当刻存在任一 110/G1 监听（desk 项）即为 registered，否则按 `unknown=routers` |
| `oc-f-220.egress` | `[]` 2520；`['aux']` 2520 | 核心集合没有 220 的重新报告（220 desk 监听在 tick4 到期后不再恢复，忠实于 boundary）；仅当 `oc-q220` 先于本包时 aux 作为路由器出口 |
| `oc-f-220` 端口 `desk` | `(False,'pruned')` / `(False,'port-down')` | 220 始终无 desk 监听；差别只在包是否落在 desk 断链窗口 |
| `oc-f-220` 端口 `aux` | `(False,'pruned')` / `(True,'router')` | 同 `oc-q220` 相对位置 |
| `oc-f-end-110`（tick5 落定探针） | `['route']` 4200；`['desk','route']` 840 | 全部 7 事件已应用；desk 监听仅在相对次序 **D < U < R**（先断、后恢复、再报告）时存活到 tick5；该相对次序在 7! 中恰占 `7!/6 = 840` |
| `oc-f-end-220` | 恒为 `['aux']` | `oc-q220` 必在 tick4 内处理且 aux 从不断开，dl8 在 tick5 仍有效 |
| closing 中 `desk` 链路 | `(up, gen=2)` 2520；`(down, gen=1)` 2520 | **D 排在 U 前**：down(gen1)→up(gen2)，末态 up/gen2；**U 排在 D 前**：初态本就 up，提前的 U 是 `unchanged`（不推进代次），随后 D 使链路停在 down/gen1 |

注意最后一行：换序甚至能改变**末态链路**（把“恢复”排在“断开”之前时，恢复事件
对初态 up 是空操作，断开成为同刻最后一个链路动作）。这是录制规则允许且模型
明确处理的合法顺序，分析必须如实把它列为“随顺序变化”，而不是把某种规范次序
当作唯一真相。

## 6. 哪些事实**一定不变**（5040 序 + gap + boundary 锚点全部成立）

1. **tick 4 到期失效集合恒定为 4 行**，身份元组（table,cause,vlan,port,group,
   deadline）严格等于：
   - `('member','timeout',110,'desk','239.4.10.9',4)`（富行还带
     `report=oc-r110-init, withdrawal=oc-w110, state='waiting'`）
   - `('member','timeout',220,'desk','239.4.20.9',4)`（`report=oc-r220-init,
     withdrawal=None, state='listening'`）
   - `('router','timeout',110,'route',None,4)`（`query=oc-q110-init`）
   - `('router','timeout',220,'aux',None,4)`（`query=oc-q220-init`）

   原因恒为 `timeout`、真实期限恒为 4，**不会**因为同刻有 down 而变成
   `link-down`，也不会因为顺序而漏失效或重复失效。
2. **挂载位置恒定规则、挂载步骤随首事件变化**：这 4 行只出现在 tick 4 第一个
   被处理事件（即排列中 `seq=0` 的 `perm[0]`）的 journal 步骤上；该步骤
   `tick=4`；其余 6 个 tick4 步骤的 `retired` 不含 timeout 行。runner 对每序
   断言 `mount_steps == [perm[0]]`，违反数为 0。
3. **`oc-down` 的断链清表内容只有两种合法形态**：空，或恰好一条
   `('member','link-down',110,'desk','239.4.10.9', deadline=8,
   trigger='oc-down', at=4, report='oc-r110')`——当且仅当 `oc-r110` 排在
   `oc-down` 之前且当时链路 up（R 学到的新项被 down 清掉）。不可能出现：
   router 类型的 desk 清退行（desk 上从无路由器发现）、220 的 desk 清退行
   （220 旧监听已在刻度首被 timeout 移除）、或把 dl4 旧项以 link-down 名义
   再清一次。
4. **固定前态读数恒定**：每序 `oc-f-pre-110 = registered ['desk','route']`、
   `oc-f-pre-220 = registered ['aux','desk']`；所有录制均通过
   `/api/normalize` 与 `/api/study`（200）。
5. **转发裁决的结构性不变量**：入口端口 `inject` 永远是 `ingress` 且不出口；
   跨 VLAN 端口对另一 VLAN 帧恒为 `other-vlan`（如 110 帧的 `lab`、220 帧的
   `leaf/route`）；每端口至多一份、出口同 VLAN 且链路 up；这些在逐端口全量
   比对中对 5040 序全部成立。
6. **来源 boundary 的锚点不变**（runner 阶段 2 经 HTTP 复核，与仓库
   `--check=ordering/deadline/closing` 的事实一致但在本命令中独立重述）：
   `b-deadline` 出口 `[]`、`b-after` 为 `['desk','route']`、`b-recovered` 为
   `['route']`、`b-before` 为 `['desk','route']`、`b-down-source` 为
   `ingress-down []`；tick4 七步 id/seq 为 shipped 顺序 `0..6`；
   `b-deadline` 步骤挂三条 dl4 timeout；`b-link-down` 步骤挂
   `(member,link-down,110,desk,239.4.10.9,8,b-link-down)`；tick6
   `b-route-down` 后 `route` 末态 `up=False/gen1`；`b-tail` 在 220/aux 的
   路由器项 dl10 由 closing（tick 11）以 timeout 记账。

## 7. 至少一对“末态一样、中途读数不同”

runner 阶段 4 对两份勾选录制做 closing 深相等断言，并核对同一报文
`oc-f-110` 的中途读数：

| 读数 | **A** `oc-collision.json`（序 A，矩阵 #0）<br>`f-110 > f-220 > r110 > q110 > q220 > down > up` | **B** `oc-pair-b.json`（序 B，矩阵 #864）<br>`f-220 > r110 > q110 > f-110 > q220 > down > up` |
| tick4 timeout 四行挂载步 | `oc-f-110`（seq0） | `oc-f-220`（seq0） |
| 同一报文 `oc-f-110` 裁决 | `unknown-routers`，egress **`[]`**；desk=`(False,pruned)`（link gen0）；route=`(False,pruned)` | `registered`，egress **`['desk','route']`**；desk=`(True,listener)`；route=`(True,router)`（处理时 D 尚未发生，gen0） |
| `oc-f-220` 裁决 | `[]`，desk pruned | `[]`，desk pruned（它在 B 中是首事件，Q220 还未执行） |
| `oc-down` 清退行 | 一条 member link-down：110/desk/G1，**dl=8**，trigger `oc-down`，来源报告 `oc-r110` | **完全相同** |
| `oc-up` 后 desk 链路 | `up=True, generation=2, event='oc-up'` | **完全相同** |
| tick5 `oc-f-end-110` | `['route']`（desk 已被清且未重学，gen2） | `['route']`（相同） |
| tick5 `oc-f-end-220` | `['aux']` | `['aux']` |
| `closing`（tick8）整包 | links 中 desk `(up,2,'oc-up')`；listeners `[]`；routers `[]`；retired 恰为两条 dl8 router timeout（110/route、220/aux） | **与 A 逐字段相等（runner 断言 `closing A == closing B`）** |

结论：A、B 的**窗口末态表项与 closing 清退完全一样**，tick5 落定探针也一样，
但同一个数据报 `oc-f-110` 在同刻中途的出口是 `[]` vs `['desk','route']`。
只盯末态的回归扫描对这对顺序无话可说；而“把同刻控制事件无条件前置于帧”
之类的顺序回归，会让 A 的首包被误投到 desk/route（A 中它本应是到期后空表
见证包），或让 B 的合法重连前投递被错误抹平。全序矩阵对每一种排列都保留了
这种中途读数。

## 8. 无事件间隔：核对真实到期刻度与日志挂载刻度

`recordings/oc-gap.json`（`ticks=10`）构造了题目要求的空窗：

- tick 0 建立四条期限均为 **4** 的动态项（110 desk 监听、110 route 路由、
  220 desk 监听、220 aux 路由）；
- tick 2 有中间包 `g-f-mid-110`，读数 `registered ['desk','route']`；
- **tick 3、4、5、6 没有任何事件**——真实到期刻度 `deadline=4` 落在空窗中央，
  但该刻度没有第一条事件，回放器不会在 tick 4 产生任何日志步骤；
- tick 7 的 `g-wake-110`（seq0）是空窗后首个事件：进入 tick 7 时
  `expire(7)` 一次性移除四条 `deadline=4 <= 7` 的表项，四行 timeout 挂在
  **`g-wake-110` 这一步（`step.tick=7`）**上；同刻 seq1 的 `g-wake-220`
  步骤 `retired=[]`；两个唤醒包都因表已空而 `unknown-routers []`；
- `closing` 在 tick 9 再失效时表已空，`closing.retired == []`（不重复记账）。

服务实际返回的挂载行（节选，完整字段见 `out/order-matrix.json` 与
`out/failure.json` 机制）：

```json
{ "table": "member", "cause": "timeout", "vlan": 110, "port": "desk",
  "group": "239.4.10.9", "deadline": 4, "report": "g-r110",
  "withdrawal": null, "state": "listening" }
```

runner 的 9 项时钟断言全部通过，核心是把两个刻度分开核对：

- **真实到期刻度 = 清退行里的 `deadline == 4`**（规则上期限恰等于刻度即失效，
  这里因空窗到 tick7 才被处理，但行内保留真实期限）；
- **日志挂载刻度 = 承载该行的 journal 步骤 `tick == 7`**；
- journal 出现过的刻度集合为 `[0, 2, 7]`，**不存在 tick 4 步骤**；
- 挂载只发生在同刻第一个事件步骤，第二包步骤不带清退行；closing 不重复清理。

这正是识别“到期被记成断链清表/挂载刻度被当成到期刻度”的直接证据：任何把
`deadline` 改写成 7、把 cause 改成 `link-down`、或在 closing 重复记账的回归
都会被断言或全字段比对抓到。

## 9. 清退原因台账（三类路径，全部逐行核对）

| 路径 | cause | 位置 | 本族中的行 | 随序性 |
| --- | --- | --- | --- | --- |
| 刻度首失效 | `timeout` | 该刻度首事件 journal 步骤 | tick4 四条 dl4（§6.1）；gap tick7 四条 dl4（§8）；collision closing tick8 两条 router dl8（恒有）+ 一条 member dl8（仅 D<U<R 的 840 序） | 内容恒定；挂载步骤 id 随 `perm[0]` 变；closing 额外行随相对次序 |
| 断开清表 | `link-down` | `oc-down` 步骤（带 `at=4, trigger=oc-down`） | 至多一条 member 110/desk/G1 dl8（R 先于 D 时） | 行数 0/1 随 R 与 D 相对次序；行内容恒定 |
| 来源录制断链 | `link-down` | boundary `b-link-down` / `b-route-down` 步骤 | desk 110/G1 dl8（trigger `b-link-down`）；route 110 dl8（trigger `b-route-down`） | 固定顺序，锚点断言 |
| 窗口末态失效 | `timeout` | `closing.retired`（不进 journal） | collision tick8 的 dl8 行；boundary tick11 的 aux/220 dl10；gap tick9 为空 | 由 closing 语义独立计算 |

`journal` 与 `closing` 是两个不同读数面：runner 同时比对两者，防止“journal 里
记了 timeout、末态快照又算一遍”或“把 closing 失效误塞进事件步骤”之类的错位。

## 10. 两个 VLAN 的核对覆盖

- **VLAN 110**：族内每序核对 `oc-f-pre-110`（tick3 基线）、`oc-f-110`
  （tick4 碰撞）、`oc-f-end-110`（tick5 落定）三个数据报 × 6 端口；gap 的
  `g-f-mid-110`/`g-wake-110`；boundary 的 `b-before/b-deadline/b-after/
  b-recovered/b-down-source` 与 110 成员/路由清退行。
- **VLAN 220**：族内每序核对 `oc-f-pre-220`、`oc-f-220`、`oc-f-end-220`；
  gap 的 `g-wake-220` 与四条含 220 的到期行；boundary 的 `b-report-other`
  前态、tick4 的 220 desk timeout 行、tick6 `b-tail`→aux/220 及 closing
  dl10 行。
- 跨 VLAN 隔离本身也在逐端口原因里被断言：110 帧在 `lab` 上为
  `other-vlan`，220 帧在 `leaf/route` 上为 `other-vlan`，一个 VLAN 的镜像/
  表项从不解释另一个 VLAN（与 README 的 VLAN 隔离规则一致）。

## 11. 失败定位能力与变异验证

失败时 runner 不做模糊断言，差异按坐标输出，例如：

```
[#0000 f-110>f-220>r110>q110>q220>down>up] 数据报 oc-f-pre-220 出口集合:
  规则预期 ['aux', 'desk']，服务返回 ['desk', 'aux']
```

`out/failure.json` 记录 `phase`（`recordings|boundary-anchor|
collision-enumeration|collision-invariant|collision-domain|pair|gap`）、
`order_index`、完整 `order` 排列与 `seq_assignment`、逐条 `diffs`、发出的
`variant_document`、`expected_bundle` 与 `actual_bundle`，可直接据此复现
“具体事件顺序、报文或表项”。

为证明它真能抓回归，已做两次临时变异（验证后均 `git checkout` 还原，
`snoopgauge/` 工作树恢复干净，命令复跑退出 0、5040/5040）：

1. **到期边界变异**：`snoopgauge/members.py` 的
   `value.deadline <= tick` 临时改为 `< tick`（期限恰等于刻度时不过期）。
   命令退出 1，在阶段 2 即定位到来源锚点：
   `boundary 锚点数据报 b-deadline: 预期 {'mode':'unknown-routers','egress':[]}，
   实际 mode=registered egress=['desk']`，并写出 `failure.json`。
2. **出口次序变异**：`snoopgauge/forwarding.py` 的
   `sorted(links.items())` 临时改为 `links.items()`（按声明顺序而非端口序）。
   boundary 锚点仍绿，阶段 3 在矩阵第 #0 序报出
   `phase=collision-enumeration, order_index=0`，精确定位到报文
   `oc-f-pre-220` 的出口列表顺序差异，`failure.json` 含该序完整录制与双方
   读数。

这说明该命令既守得住 `boundary` 原始样例的已知事实，也守得住 5040 序全空间
里的顺序相关回归；任何一步失败都能定位到顺序、报文、端口或清退行。

## 12. 产物、扩展与边界

- `ordering_lab/family.py`：族定义、顺序空间声明（`CORE_IDS/ORDER_A/ORDER_B`）、
  从 `examples/boundary.json` 装配录制；`python3 -m ordering_lab.build_recordings`
  据此重写 `recordings/*.json`。runner 启动时校验勾选文件与派生定义逐字段一致，
  手改文件会得到“请重新生成”的明确失败。
- `ordering_lab/oracle.py`：独立规则预言机，可单独复用做差分。
- `ordering_lab/service.py`：临时回环 HTTP 入口客户端。
- `ordering_lab/verify.py`：五阶段核对、值域契约、差异定位、报告/失败落盘。
- `ordering_lab/out/order-matrix.json`：全量矩阵（含每序签名、72 类、取值域、
  代表对、gap 检查）；`out/failure.json`：仅失败时生成。`out/` 不入库。
- 想扩大顺序空间：在 `family.py` 的 `CORE_IDS` 中增删同刻事件即可，runner 会
  自动按新的 `n!` 枚举（7 事件约 10 秒；8 事件 40320 序按当前 HTTP 吞吐约
  80–120 秒，仍在常规超时内），并要求同步更新 `EXPECTED_DOMAINS` 手推契约与
  勾选录制。
- 本核对是离线模型与 HTTP 回放一致性验证，不涉及真实设备；镜像证据、凭据
  复算、Web 工作台等能力仍由 `python3 -m snoopgauge --check=observation|
  receipt|web` 等既有生产入口检查覆盖。

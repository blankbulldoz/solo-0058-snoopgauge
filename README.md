# 听栅 · 二层组播回放台

导入标准化的交换机事件，检查 IPv4 组播数据报的逐端口转发、镜像证据和策略差异。

## 运行

需要 Python 3.11+ 和支持原生 JavaScript 模块的浏览器。服务只监听回环地址，运行时使用 Python 标准库。

```bash
python3 -m compileall -q snoopgauge
python3 -m snoopgauge --port 8846
```

打开 `http://127.0.0.1:8846`。默认加载青砾楼样例。点击数据报查看出口与镜像，在控制事件中查看老化和链路清表，在策略对照查看变化。通过「编辑 / 导入」修改并运行 JSON，或导入已导出的凭据复算。

双录交接核对台在 `http://127.0.0.1:8846/handoff`（主页工具栏「双录交接核对」进入）。它同时载入两台交换机的录制，标出上联端口、VLAN 重标对应、整段固定偏移范围、单跳延时上限和下游采全入口时段；对每个允许的整刻偏移求解释交接最多的一对一配对，并跨偏移汇总四类结论。样例 `examples/handoff.json` 内含 VLAN 重标、延时/覆盖边界、重复副本，演示「配对对象变但交接结论不变」与「是否交接随偏移改变」两种情形。

## 文件与接口

| 文件 | 用途 |
| --- | --- |
| `examples/bench.json` | 双 VLAN、同组多源、镜像覆盖重叠、端口重连 |
| `examples/boundary.json` | 同刻顺序、监听/路由器老化边界和断开入口 |
| `examples/incident.json` | 链路恢复、邻接超时与不完整镜像 |
| `examples/handoff.json` | 双录交接对：VLAN 重标、延时/覆盖边界、重复报文与四类结论 |
| `snoopgauge/handoff.py` | 双录对齐、逐偏移最大一对一配对与四类交接裁决 |
| `snoopgauge/web/handoff.html` / `handoff.js` / `handoff.css` | 双录交接核对台 |
| `PROJECT_SPEC.md` | 精确的状态、转发、观察和规则版本语义 |

`GET /api/sample/{bench,boundary,incident,handoff}` 取样例。`POST /api/normalize` 验证并返回规范输入。`POST /api/study` 回放两套策略。`POST /api/receipt` 生成凭据。`POST /api/verify` 验证规则版本与摘要并返回可复算输入。`POST /api/handoff` 接受 `{title, upstream, downstream, alignment}` 双录交接记录并返回逐偏移配对、四类裁决与两边回放证据；`GET /handoff` 提供核对台页面。POST 使用 UTF-8 JSON，最大 2 MiB。无效输入返回带错误信息的 JSON。录制最多 24 个物理端口、16 个 VLAN、1500 条事件和 10000 个刻度。时间单位由录制者选择，同一录制内保持一致。样例只使用合成事件。

正式测试延后。可运行清单中所有生产入口检查，或挑选其中一项。

```bash
python3 -m snoopgauge --check=ordering
python3 -m snoopgauge --check=observation
python3 -m snoopgauge --check=receipt
python3 -m snoopgauge --check=handoff
```

## 双录交接核对

两份录制的事件编号互不通用，对齐只使用标出的上联端口、VLAN 对应和数据报身份。约定 `下游刻度 = 上游刻度 + 固定偏移 o + 单跳延时 d`，其中 `o` 取用户给出的整数区间内每个整刻，`0 ≤ d ≤ max_delay`；候选边要求映射后 VLAN 相同且 `(组, 源, 长度)` 相同、下游帧的入口正是标出的下游上联口。每个偏移先在候选图上求基数最大的一对一匹配（一份副本在同一偏移内只能认领一次；确定性次序给出规范配对，并用相反处理次序暴露同基数替代）。跨全部偏移与最优配对，对每个上游数据报给出四类结论：

- `upstream-not-uplinked`：上游冷启动回放的逐端口裁决不含标出的上联口（剪枝、其他 VLAN、出口断开或入口断开），不进入配对；
- `handoff-supported`：每个允许偏移下都被某个最大一对一配对认领；配对对象可随偏移或重复副本轮换，但交接结论一致；
- `not-found-covered`：所有偏移下都无配对，且每个偏移的完整延时到达区间都落在下游「采全入口」时段内——可比且采全仍找不到交接；
- `inconclusive`：仅部分偏移能认领（偏移不收敛）、只有竞争名额（重复副本无法唯一认领）、VLAN 对应缺失，或预期区间未被采全时段完整覆盖。

每条裁决都携带上游帧与上联口裁决行（链路代次、监听/路由来源、镜像判定）、下游配对帧与下联入口端口证据、逐偏移场景和采全覆盖区间；`/api/handoff` 响应同时嵌入两边完整回放、日志与期末态，可直接回查事件编号。`examples/handoff.json` 的故事：`u-g0` 演示 120→320 重标与延时上界；`u-g2a/u-g2b` 是同组同源同长度的两份重复报文，在偏移 0 的最优配对中交叉换配（`u-g2a→d-g2b` 延时 4、`u-g2b→d-g2a` 延时 0），但两份在全部偏移下都被认领，结论不变；`u-g3` 只在偏移 +1 满足延时边界，是否交接随偏移改变而存疑；`u-g4` 在采全窗口内无下游副本，判采全未见交接；`u-g5` 的预期区间越过采全窗口末端，判覆盖不足；`u-g7` 上游上联被剪枝且上联镜像确认未投递，同键的下游 `d-g7` 诱饵永不被认领；`u-g8` 发生在上联口断开代次内；`u-g9` 在恢复并重学后落入第二段采全窗口。

# 听栅 · 二层组播回放台

导入标准化的交换机事件，检查 IPv4 组播数据报的逐端口转发、镜像证据和策略差异。

## 运行

需要 Python 3.11+ 和支持原生 JavaScript 模块的浏览器。服务只监听回环地址，运行时使用 Python 标准库。

```bash
python3 -m compileall -q snoopgauge
python3 -m snoopgauge --port 8846
```

打开 `http://127.0.0.1:8846`。默认加载青砾楼样例。点击数据报查看出口与镜像，在控制事件中查看老化和链路清表，在策略对照查看变化。通过「编辑 / 导入」修改并运行 JSON，或导入已导出的凭据复算。

## 文件与接口

| 文件 | 用途 |
| --- | --- |
| `examples/bench.json` | 双 VLAN、同组多源、镜像覆盖重叠、端口重连 |
| `examples/boundary.json` | 同刻顺序、监听/路由器老化边界和断开入口 |
| `examples/incident.json` | 链路恢复、邻接超时与不完整镜像 |
| `PROJECT_SPEC.md` | 精确的状态、转发、观察和规则版本语义 |

`GET /api/sample/{bench,boundary,incident}` 取样例。`POST /api/normalize` 验证并返回规范输入。`POST /api/study` 回放两套策略。`POST /api/receipt` 生成凭据。`POST /api/verify` 验证规则版本与摘要并返回可复算输入。POST 使用 UTF-8 JSON，最大 2 MiB。无效输入返回带错误信息的 JSON。录制最多 24 个物理端口、16 个 VLAN、1500 条事件和 10000 个刻度。时间单位由录制者选择，同一录制内保持一致。样例只使用合成事件。

正式测试延后。可运行清单中所有生产入口检查，或挑选其中一项。

```bash
python3 -m snoopgauge --check=ordering
python3 -m snoopgauge --check=observation
python3 -m snoopgauge --check=receipt
```

## 同刻换序回归族（ordering_lab）

上线前排查“被末态掩盖”的同刻回归：从 `examples/boundary.json` 派生跨两个 VLAN
（物理口 `desk` 同时在 110/220）的碰撞录制族，固定刻度前状态与 tick 4 同刻
事件集合（报告、查询×2、断开、恢复、两个 VLAN 各一份数据报），枚举录制规则
允许的全部 `7! = 5040` 个合法 `seq` 顺序，经临时回环 HTTP 服务的 `/api/study`
入口，用不依赖服务实现的独立规则预言机逐包/逐端口/逐清退行核对，并内置
“末态相同、中途读数不同”代表对与无事件间隔的真实到期刻度（deadline=4）/
日志挂载刻度（step.tick=7）断言。

```bash
python3 -m ordering_lab
```

约 10 秒跑完，退出码 0/1/2；失败时输出具体事件顺序、报文、端口或表项，并写
`ordering_lab/out/failure.json`。完整推导（哪些出口与清退原因随序变化、哪些
恒定、72 个行为等价类、变异定位验证）见 `ordering_lab/ORDERING_ANALYSIS.md`。
派生录制在 `ordering_lab/recordings/`，可用 `python3 -m ordering_lab.build_recordings`
重新生成。

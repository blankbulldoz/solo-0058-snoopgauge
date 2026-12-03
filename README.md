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

## 交班诊断包（examples/incident.json）

`diagnosis/HANDOFF.md` 是「雾梁楼 · 恢复窗口镜像摘录」断链复盘的可复核排查结论：最早资格变化（`route` 路由器资格在 t3 到期）、两套策略各自的首个镜像偏差（右策略 `i-during@route` 额外副本、左策略 `i-after@route` 预计却未见）、空窗后恢复证据的帧（`i-after@leaf`），以及两项怀疑的单条件对照复放（提前续查询 / 重连后立即补报）和下次加测 `aux@t4` 的判别决策表。

```bash
bash diagnosis/replay.sh          # 重新生成对照输入、对照报告、凭据并跑 21 项自检
```

对照输入在 `diagnosis/inputs/`，逐帧台账与矩阵在 `diagnosis/out/comparison.md`，凭据在 `diagnosis/out/receipts/`，均可经 `POST /api/study` 与 `POST /api/verify` 独立复算。

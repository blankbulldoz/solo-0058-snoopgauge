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
| `examples/sources.json` | 按听众源选择、include/exclude 同口合并、未知组接管边界与重连重获 |
| `PROJECT_SPEC.md` | 精确的状态、转发、观察和规则版本语义 |

`GET /api/sample/{bench,boundary,incident,sources}` 取样例。`POST /api/normalize` 验证并返回规范输入。`POST /api/study` 回放两套策略。`POST /api/receipt` 生成凭据。`POST /api/verify` 验证规则版本与摘要并返回可复算输入。POST 使用 UTF-8 JSON，最大 2 MiB。无效输入返回带错误信息的 JSON。录制最多 24 个物理端口、16 个 VLAN、1500 条事件和 10000 个刻度。时间单位由录制者选择，同一录制内保持一致。样例只使用合成事件。

正式测试延后。可运行清单中所有生产入口检查，或挑选其中一项。

```bash
python3 -m snoopgauge --check=ordering
python3 -m snoopgauge --check=observation
python3 -m snoopgauge --check=receipt
python3 -m snoopgauge --check=sources
```

## 按听众源选择

`listen` 事件在 `(VLAN,组,端口,听众)` 上建立带期限的按源贡献：`include` 只收清单内源，`exclude` 收清单外源。同一端口可挂多台机器的多份贡献，合并后决定该口是否收到一份；带 `listener` 的 `withdraw` 可携带源清单做部分离开，只撤该听众自己的贡献。普通无源 `report` 与这些记录并存，在自身期限内继续贡献整组需求。只要组仍有任意活动监听（普通或按源），未知组策略就不接管；数据报解释里的「按源听众放行 / 按源清单剪枝」会列出每一份贡献及到期刻度。

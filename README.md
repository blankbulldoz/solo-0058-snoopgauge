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
| `examples/windows.json` | 双 VLAN 策略窗口：窗口前报告、窗口内续期、重叠窗口与窗口外差异 |
| `PROJECT_SPEC.md` | 精确的状态、转发、观察和规则版本语义 |

`GET /api/sample/{bench,boundary,incident}` 取样例。`POST /api/normalize` 验证并返回规范输入。`POST /api/study` 回放两套策略。`POST /api/receipt` 生成凭据。`POST /api/verify` 验证规则版本与摘要并返回可复算输入。POST 使用 UTF-8 JSON，最大 2 MiB。无效输入返回带错误信息的 JSON。录制最多 24 个物理端口、16 个 VLAN、1500 条事件和 10000 个刻度。时间单位由录制者选择，同一录制内保持一致。样例只使用合成事件。

正式测试延后。可运行清单中所有生产入口检查，或挑选其中一项。

```bash
python3 -m snoopgauge --check=ordering
python3 -m snoopgauge --check=observation
python3 -m snoopgauge --check=windows
python3 -m snoopgauge --check=receipt
```

## 叠加策略窗口

候选策略除了沿用整套参数对象（`member_ttl`、`router_ttl`、`withdraw_wait`、`unknown`、`pinned`），还可以写成 `{ "base": <整套参数>, "amendments": [...] }`，在基线之上按 VLAN 和刻度区间 `[start,end)` 叠加候选设置。每个窗口用 `id`、`vlan`、`start`、`end`、`priority` 标识，只携带需要调整的属性。

- 窗口只影响所属 VLAN；不同 VLAN 的窗口互不干扰。同 VLAN 的两个窗口在重叠刻度若改的是不同属性，可以同时生效；若改同一属性且 `priority` 相同，输入在回放前即被拒绝，`priority` 更高者优先。
- 转发资格始终按数据报当刻、当 VLAN 的有效规则裁决。已建立的监听和路由器期限按创建或续期时的参数运行，窗口结束不会改写既有期限；只有新的报告、离开或查询才读取当刻参数。每条表项和逐包裁决都带 `ttl_source` / 生效来源，可追溯到具体窗口或基线。
- 窗口结束后仍存在的差异，在数据报视图点开即可回看窗口内的控制事件、当时的有效规则及来源。原整套候选策略无需改动即可继续导入、复算与凭据校验。

# incident 交班诊断包（雾梁楼 · 恢复窗口镜像摘录）

本目录是 `examples/incident.json` 的可复核排查结论与对照复放包。结论正文见
[`HANDOFF.md`](./HANDOFF.md)；机器生成的逐帧台账与对照矩阵见
[`out/comparison.md`](./out/comparison.md)（由脚本生成，勿手改）。

## 一键复放

```bash
bash diagnosis/replay.sh
# 或：
python3 -I diagnosis/replay_diagnosis.py
```

脚本只依赖 Python 3.11+ 标准库和仓库内 `snoopgauge` 包，会：

1. 回放原录制的两套既有策略（`left=unknown:flood`、`right=unknown:routers`）；
2. 生成两份“单次只改一项条件”的对照输入（以及刻度/VLAN 分解变体）；
3. 输出基线与各对照的逐帧、逐端口出口/理由/镜像证据差异到 `out/`；
4. 为基线和 canonical 对照生成回放凭据并在进程内 `verify`；
5. 运行 21 项事实自检，任一不符即以非零码退出。

## 文件地图

| 路径 | 作用 |
| --- | --- |
| `HANDOFF.md` | 给下一班的排查结论：最早资格变化、首个镜像偏差、证据恢复帧、两项怀疑的对照复放、归因边界、下次加测建议 |
| `replay_diagnosis.py` | 生成器 + 比对 + 自检（唯一事实来源，可重复运行） |
| `replay.sh` | 编译检查 + 运行生成器 + 打印 HTTP 复核命令 |
| `inputs/incident.base.json` | 原工作记录的同内容副本（便于与对照件一起导入） |
| `inputs/incident.cf-a-router-renew-early.json` | **怀疑一对照**：仅在 t2.seq1 增加一条 `route/110` 续查询（提前于 t3 到期边界） |
| `inputs/incident.cf-a-router-renew-boundary.json` | 怀疑一边界变体：续查询放在 t3.seq1（i-edge 之后），可跨过 t4/t5 |
| `inputs/incident.cf-b-desk-immediate.json` | **怀疑二对照（canonical）**：desk 在 t5 重连后立即补报 110+220 两条订阅；tick5 原帧 seq 顺延 |
| `inputs/incident.cf-b-desk-110.json` / `cf-b-desk-220.json` | 怀疑二的单 VLAN 分解，用于定位变化落在哪个 VLAN/报文 |
| `out/comparison.md` / `comparison.json` | 自动生成的基线台账、CF-A 刻度矩阵、CF-B VLAN 矩阵、自检结果 |
| `out/*-study.json` | 各场景完整 `/api/study` 等价结果（含 journal、逐端口证据、期末态、计数） |
| `out/self-check.txt` | 21 项自检的逐条 PASS/FAIL |
| `out/receipts/*.receipt.json` | 规则版本 `snoopgauge-1` 回放凭据，可用 `/api/verify` 独立复算 |

## 用服务逐项核对

```bash
python3 -m snoopgauge --port 8846
# 浏览器 http://127.0.0.1:8846 → 编辑/导入 → 选择 diagnosis/inputs/ 下的 JSON
curl -s -X POST http://127.0.0.1:8846/api/study \
  --data-binary @diagnosis/inputs/incident.cf-b-desk-immediate.json
curl -s -X POST http://127.0.0.1:8846/api/verify \
  --data-binary @diagnosis/out/receipts/incident.base.receipt.json
```

也可以运行仓库自带的生产工作流检查（含 `incident` 用例）：

```bash
python3 -m snoopgauge --check=incident
```

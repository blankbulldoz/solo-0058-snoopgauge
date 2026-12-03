#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
听栅 · examples/incident.json 交班诊断的可重放生成器（仅用 Python 标准库 + 本仓库 snoopgauge）。

做三件事：
1. 用仓库自带引擎回放原录制的两套既有策略（left=unknown:flood，right=unknown:routers），
   导出逐帧、逐端口裁决与镜像证据台账（out/baseline-study.json、out/comparison.md）。
2. 构造两项“一次只改单项条件”的对照工作记录并写入 inputs/：
   - CF-A 提前续上上联路由器资格：只增加一条 route/110 的 query（续查询），其余与原录制逐字一致；
     另给一个续查询刻度矩阵（tick 1/2/3/4）说明 TTL=3 与“期限恰等于刻度在首事件前失效”的边界。
   - CF-B 重连后立即补报：只在 i-up(tick5,seq0) 之后、i-after/i-other 之前插入 desk 的
     IGMP report（VLAN110、VLAN220 可分别或同时）；为保持 (tick,seq) 唯一且原事件相对顺序不变，
     仅把 tick5 原有两个帧的 seq 顺延（i-after 1->3、i-other 2->4），事件身份与数据不变。
3. 对基线与各对照做出口/模式/证据差异比对，运行内置事实自检，并为基线与两个 canonical 对照
   生成可由 `python3 -m snoopgauge --check=receipt` 同款逻辑复算的回放凭据（out/receipts/）。

用法：
    python3 diagnosis/replay_diagnosis.py            # 生成全部输入/产物并自检
    python3 -I diagnosis/replay_diagnosis.py         # 隔离模式亦可（脚本会自行加入仓库根）

也可以直接用 HTTP 入口复核（先 python3 -m snoopgauge --port 8846）：
    curl -s -X POST http://127.0.0.1:8846/api/study --data-binary @diagnosis/inputs/incident.cf-a-router-renew-early.json
    curl -s -X POST http://127.0.0.1:8846/api/verify --data-binary @diagnosis/out/receipts/incident.base.receipt.json
"""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from snoopgauge import RULESET  # noqa: E402
from snoopgauge.receipt import seal, verify  # noqa: E402
from snoopgauge.workbench import load_workbench  # noqa: E402

BASE_PATH = ROOT / "examples" / "incident.json"
DIAG_DIR = ROOT / "diagnosis"
INPUTS_DIR = DIAG_DIR / "inputs"
OUT_DIR = DIAG_DIR / "out"
RECEIPT_DIR = OUT_DIR / "receipts"

GROUP = "239.4.10.9"
FRAME_ORDER = ["i-steady", "i-edge", "i-during", "i-after", "i-other", "i-vlan220", "i-clear"]
SIDES = ("left", "right")
SIDE_LABEL = {"left": "left · unknown=flood（泛洪）", "right": "right · unknown=routers（仅路由器）"}

DISAGREE = {"missing": "预计却未见", "unexpected": "额外副本"}


# ---------------------------------------------------------------- 输入构造

def load_base() -> dict:
    return json.loads(BASE_PATH.read_text(encoding="utf-8"))


def dump_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def write_input(path: Path, doc: dict) -> None:
    """写对照输入时把事件按 (tick,seq) 排好，便于交班直接按时间线阅读（引擎归一化也会排序）。"""
    ordered = copy.deepcopy(doc)
    ordered["recording"]["events"].sort(key=lambda e: (e["tick"], e["seq"]))
    dump_json(path, ordered)


def build_cf_a(base: dict, tick: int, seq: int, event_id: str, title_tag: str) -> dict:
    """CF-A：唯一改动 = 增加一条上联（route, VLAN110）一般查询，刷新动态路由器期限。"""
    doc = copy.deepcopy(base)
    doc["recording"]["events"].append({
        "id": event_id,
        "tick": tick,
        "seq": seq,
        "kind": "query",
        "port": "route",
        "vlan": 110,
    })
    doc["recording"]["title"] = f'{base["recording"]["title"]} [CF-A {title_tag}]'
    return doc


def build_cf_b(base: dict, vlans: tuple[int, ...], tag: str) -> dict:
    """CF-B：唯一条件改动 = desk 在 t5 链路恢复后立即补报其原有订阅。

    为让补报排在 i-up(5,0) 与两个 tick5 帧之间且满足 (tick,seq) 唯一，
    把 tick5 原有序列顺延：i-up 保持 0；新报告占用 1..k；i-after、i-other 顺延。
    原事件的 id/tick/kind/port/数据全部不变，相对顺序不变。
    """
    doc = copy.deepcopy(base)
    events = doc["recording"]["events"]
    t5 = sorted((e for e in events if e["tick"] == 5), key=lambda e: e["seq"])
    assert [e["id"] for e in t5] == ["i-up", "i-after", "i-other"], [e["id"] for e in t5]
    by_id = {e["id"]: e for e in t5}
    by_id["i-up"]["seq"] = 0
    next_seq = 1
    new_reports = []
    for vlan in vlans:
        report = {
            "id": f"cf-b-report-v{vlan}",
            "tick": 5,
            "seq": next_seq,
            "kind": "report",
            "port": "desk",
            "vlan": vlan,
            "group": GROUP,
        }
        next_seq += 1
        new_reports.append(report)
    for event_id in ("i-after", "i-other"):
        by_id[event_id]["seq"] = next_seq
        next_seq += 1
    events.extend(new_reports)
    doc["recording"]["title"] = f'{base["recording"]["title"]} [CF-B {tag}]'
    return doc


# ---------------------------------------------------------------- 回放与比对

def run_study(doc: dict) -> dict:
    return load_workbench(copy.deepcopy(doc)).study()


def deviation_rows(study: dict, side: str) -> list[dict]:
    """按事件位置、端口排序的镜像预测偏差（missing / unexpected）。uncovered 不算偏差。"""
    rows = []
    for fid in FRAME_ORDER:
        frame = study[side]["frames"][fid]
        for port in frame["ports"]:
            status = port["evidence"]["status"]
            if status in DISAGREE:
                rows.append(dict(frame=fid, tick=frame["tick"], seq=frame["seq"],
                                 vlan=frame["vlan"], port=port["port"], status=status,
                                 label=DISAGREE[status], windows=port["evidence"]["windows"],
                                 seen=port["evidence"]["seen"],
                                 predicted=port["forward"], reason=port["reason"]))
    return rows


def egress_map(study: dict, side: str) -> dict:
    return {fid: list(study[side]["frames"][fid]["egress"]) for fid in FRAME_ORDER}


def mode_map(study: dict, side: str) -> dict:
    return {fid: study[side]["frames"][fid]["mode"] for fid in FRAME_ORDER}


def compare_studies(base_study: dict, cf_study: dict) -> dict:
    result = {}
    for side in SIDES:
        changes = []
        for fid in FRAME_ORDER:
            bf, cf = base_study[side]["frames"][fid], cf_study[side]["frames"][fid]
            port_edits = []
            for bp, cp in zip(bf["ports"], cf["ports"], strict=True):
                edits = {}
                if bp["forward"] != cp["forward"]:
                    edits["forward"] = {"old": bp["forward"], "new": cp["forward"]}
                if bp["reason"] != cp["reason"]:
                    edits["reason"] = {"old": bp["reason"], "new": cp["reason"]}
                bs, cs = bp["evidence"]["status"], cp["evidence"]["status"]
                if bs != cs:
                    edits["evidence"] = {"old": bs, "new": cs}
                if edits:
                    port_edits.append(dict(port=cp["port"], **edits))
            if bf["egress"] != cf["egress"] or bf["mode"] != cf["mode"] or port_edits:
                changes.append(dict(frame=fid, tick=cf["tick"], seq=cf["seq"], vlan=cf["vlan"],
                                    base_mode=bf["mode"], cf_mode=cf["mode"],
                                    base_egress=list(bf["egress"]), cf_egress=list(cf["egress"]),
                                    port_edits=port_edits))
        result[side] = changes
    return result


def qualification_timeline(base_study: dict) -> list[dict]:
    """从左策略 journal（两策略计时相同，资格变化一致）提取学习/翻转/失效事实。"""
    rows = []
    for step in base_study["left"]["journal"]:
        if step["effect"] in ("router-learned", "learned", "renewed"):
            e = {k: step.get(k) for k in ("id", "tick", "seq", "kind", "port", "vlan", "group")}
            rows.append(dict(tick=step["tick"], seq=step["seq"], at_event=step["id"],
                             effect=step["effect"], learned=e))
        for ret in step.get("retired", []):
            rows.append(dict(tick=step["tick"], seq=step["seq"], at_event=step["id"],
                             effect=step["effect"], retired=ret))
    rows.sort(key=lambda r: (r["tick"], r["seq"]))
    return rows


# ---------------------------------------------------------------- Markdown 渲染

def md_table(headers: list[str], rows: list[list]) -> str:
    out = ["| " + " | ".join(headers) + " |",
           "| " + " | ".join("---" for _ in headers) + " |"]
    for row in rows:
        out.append("| " + " | ".join(str(cell).replace("\n", "<br>") for cell in row) + " |")
    return "\n".join(out)


def render_baseline_tables(base_doc: dict, base_study: dict) -> str:
    lines = ["## 1. 原录制与两套策略的基线裁决", ""]
    lines.append(f'- 规则版本：`{RULESET}`；录制：`examples/incident.json`（{base_doc["recording"]["title"]}，ticks={base_doc["recording"]["ticks"]}）')
    lines.append("- 左策略 `left`：member_ttl=9 / router_ttl=3 / withdraw_wait=3 / unknown=**flood** / pinned=[]")
    lines.append("- 右策略 `right`：同计时器，unknown=**routers** / pinned=[]；两侧均从同一录制冷启动。")
    lines.append("")
    rows = []
    for fid in FRAME_ORDER:
        fL, fR = base_study["left"]["frames"][fid], base_study["right"]["frames"][fid]
        rows.append([fid, f"t{fL['tick']}.{fL['seq']}", fL["vlan"],
                     fL["mode"], fR["mode"],
                     "、".join(fL["egress"]) or "∅", "、".join(fR["egress"]) or "∅"])
    lines.append(md_table(["报文", "位置", "VLAN", "左模式", "右模式", "左出口", "右出口"], rows))
    lines.append("")
    lines.append("### 1.1 逐端口：转发理由 × 镜像证据（覆盖窗口为半开 [start,end)）")
    lines.append("")
    rows = []
    for fid in FRAME_ORDER:
        fL, fR = base_study["left"]["frames"][fid], base_study["right"]["frames"][fid]
        for pL, pR in zip(fL["ports"], fR["ports"], strict=True):
            evL, evR = pL["evidence"], pR["evidence"]
            wins = "、".join(evL["windows"]) if evL["windows"] else "—"
            seen = {True: "目击", False: "窗内无目击"}.get(evL["seen"], "—") if evL["status"] != "uncovered" else "—"
            rows.append([
                fid, f"t{fL['tick']}", pL["port"],
                "是" if pL["forward"] else "否", pL["reason"], evL["status"],
                "是" if pR["forward"] else "否", pR["reason"], evR["status"],
                wins, seen,
            ])
    lines.append(md_table(
        ["报文", "刻度", "端口", "L转发", "L理由", "L证据", "R转发", "R理由", "R证据", "命中窗口", "目击"],
        rows))
    lines.append("")
    obs = base_doc["observation"]
    frame_meta = {e["id"]: (e["tick"], e["vlan"])
                  for e in base_doc["recording"]["events"] if e["kind"] == "frame"}

    def sightings_in_window(w) -> list[str]:
        hits = []
        for s in obs["seen"]:
            tick, vlan = frame_meta[s["frame"]]
            if (s["port"] == w["port"] and vlan == w["vlan"]
                    and w["start"] <= tick < w["end"]):
                hits.append(s["frame"])
        return hits

    lines.append("### 1.2 原始镜像窗口与目击（交班核对的原始事实）")
    lines.append("")
    wrows = [[w["id"], w["vlan"], w["port"], f'[{w["start"]},{w["end"]})',
              "；".join(sightings_in_window(w)) or "（无目击记录）"]
             for w in obs["windows"]]
    lines.append(md_table(["窗口", "VLAN", "端口", "区间", "落在本窗口内的目击帧"], wrows))
    lines.append("")
    lines.append("目击清单（`observation.seen`，每条都通过“必须在覆盖内”校验）：")
    lines.append("")
    lines.append("`" + "`、`".join(f'{s["frame"]}@{s["port"]}' for s in obs["seen"]) + "`")
    lines.append("")
    return "\n".join(lines)


def render_timeline(base_study: dict) -> str:
    lines = ["## 2. 资格变化时间线（引擎 journal 事实）", ""]
    rows = []
    for item in qualification_timeline(base_study):
        pos = f"t{item['tick']}.{item['seq']}"
        if "retired" in item:
            r = item["retired"]
            if r["cause"] == "timeout":
                detail = (f'到期失效 {r["table"]} ({r["vlan"]},{r["port"]}) '
                          f'deadline={r["deadline"]} 来源查询={r.get("query")} '
                          f'（在事件 {item["at_event"]} 当刻首事件前）')
            else:
                detail = (f'链路清表 {r["table"]} ({r["vlan"]},{r["group"]},{r["port"]}) '
                          f'deadline={r["deadline"]} 触发={r.get("trigger")}')
            rows.append([pos, item["at_event"], "retired", detail])
        else:
            e = item["learned"]
            extra = f'vlan={e.get("vlan")}' if e.get("vlan") else ""
            grp = f' group={e["group"]}' if e.get("group") else ""
            rows.append([pos, e["id"], item["effect"],
                          f'{e["kind"]} port={e["port"]} {extra}{grp}'])
    lines.append(md_table(["位置", "事件", "journal 效果", "资格变化"], rows))
    lines.append("")
    return "\n".join(lines)


def render_delta_section(title: str, matrix: list[dict]) -> str:
    lines = [f"## {title}", ""]
    for scenario in matrix:
        lines.append(f'### {scenario["name"]}')
        lines.append("")
        lines.append(f'- 单项改动：{scenario["edit"]}')
        for side in SIDES:
            changes = scenario["compare"][side]
            if not changes:
                lines.append(f'- **{SIDE_LABEL[side]}**：出口集合、模式、证据判定均无变化。')
                continue
            lines.append(f'- **{SIDE_LABEL[side]}**：')
            for ch in changes:
                lines.append(f'  - `{ch["frame"]}`（t{ch["tick"]} VLAN{ch["vlan"]}）模式 {ch["base_mode"]} → {ch["cf_mode"]}；'
                             f'出口 {("、".join(ch["base_egress"]) or "∅")} → {("、".join(ch["cf_egress"]) or "∅")}')
                for pe in ch["port_edits"]:
                    bits = [f'端口 `{pe["port"]}`']
                    if "forward" in pe:
                        bits.append(f'转发 {pe["forward"]["old"]}→{pe["forward"]["new"]}')
                    if "reason" in pe:
                        bits.append(f'理由 {pe["reason"]["old"]}→{pe["reason"]["new"]}')
                    if "evidence" in pe:
                        bits.append(f'证据 {pe["evidence"]["old"]}→{pe["evidence"]["new"]}')
                    lines.append('    - ' + "；".join(bits))
        lines.append("")
    return "\n".join(lines)


# ---------------------------------------------------------------- 自检

class Checks:
    def __init__(self):
        self.results = []

    def expect(self, name: str, condition: bool, detail: str = ""):
        self.results.append(dict(name=name, ok=bool(condition), detail=detail))
        if not condition:
            raise AssertionError(f"自检失败：{name} {detail}")


def run_self_checks(base_doc, base_study, scenarios) -> list[dict]:
    ck = Checks()
    bL, bR = base_study["left"]["frames"], base_study["right"]["frames"]

    ck.expect("基线左策略出口", egress_map(base_study, "left") == {
        "i-steady": ["desk", "route"],
        "i-edge": ["desk"],
        "i-during": ["aux", "leaf", "route"],
        "i-after": ["aux", "desk", "leaf", "route"],
        "i-other": ["aux", "desk", "lab"],
        "i-vlan220": ["desk"],
        "i-clear": ["desk"],
    }, json.dumps(egress_map(base_study, "left"), ensure_ascii=False))
    ck.expect("基线右策略出口", egress_map(base_study, "right") == {
        "i-steady": ["desk", "route"],
        "i-edge": ["desk"],
        "i-during": [],
        "i-after": [],
        "i-other": [],
        "i-vlan220": ["desk"],
        "i-clear": ["desk"],
    }, json.dumps(egress_map(base_study, "right"), ensure_ascii=False))

    # 最早资格变化：第一条 journal 失效记录 = t3 route 动态路由器到期
    timeline = qualification_timeline(base_study)
    retired_first = next(r["retired"] for r in timeline if "retired" in r)
    ck.expect("最早资格变化=route 路由器资格 t3 到期",
              (retired_first["table"], retired_first["vlan"], retired_first["port"],
               retired_first["deadline"], retired_first["cause"], retired_first.get("query"))
              == ("router", 110, "route", 3, "timeout", "i-query"),
              json.dumps(retired_first, ensure_ascii=False))

    # 首个镜像偏差（按帧位置+端口序）
    dL = deviation_rows(base_study, "left")
    dR = deviation_rows(base_study, "right")
    ck.expect("左策略首个镜像偏差=i-after@route missing(t5)",
              [(r["frame"], r["port"], r["status"]) for r in dL[:1]] == [("i-after", "route", "missing")],
              json.dumps(dL, ensure_ascii=False))
    ck.expect("右策略首个镜像偏差=i-during@route unexpected(t4)",
              [(r["frame"], r["port"], r["status"]) for r in dR[:1]] == [("i-during", "route", "unexpected")],
              json.dumps(dR, ensure_ascii=False))
    ck.expect("左策略全部偏差仅 i-after@route missing",
              [(r["frame"], r["port"], r["status"]) for r in dL] == [("i-after", "route", "missing")],
              json.dumps(dL, ensure_ascii=False))

    # 空窗与证据恢复
    ck.expect("空窗刻度 i-during 的 leaf 未覆盖",
              bL["i-during"]["ports"][[p["port"] for p in bL["i-during"]["ports"]].index("leaf")]["evidence"]["status"] == "uncovered")
    leaf_after_L = next(p for p in bL["i-after"]["ports"] if p["port"] == "leaf")
    ck.expect("空窗结束后 i-after@leaf 左策略 confirmed 且命中 i-leaf-after",
              leaf_after_L["evidence"]["status"] == "confirmed"
              and leaf_after_L["evidence"]["windows"] == ["i-leaf-after"]
              and leaf_after_L["evidence"]["seen"] is True)
    leaf_after_R = next(p for p in bR["i-after"]["ports"] if p["port"] == "leaf")
    ck.expect("i-after@leaf 在右策略为 unexpected",
              leaf_after_R["evidence"]["status"] == "unexpected")

    # 新观测规划候选：aux 是 t4 唯一“原录制无任何镜像窗口且在 VLAN110 内”的可判别端口
    mirrored = {(w["vlan"], w["port"]) for w in base_doc["observation"]["windows"]}
    v110_ports = set(base_doc["recording"]["vlans"][0]["ports"])  # 110 是第一个 vlan 块
    never = sorted(p for p in v110_ports if (110, p) not in mirrored and p != "inject")
    ck.expect("t4 可新增观测的无镜像下游端口只有 aux", never == ["aux"], json.dumps(never))

    # CF-A 矩阵关键事实
    cf_a_early = scenarios["cf_a_early"]
    cmp_early = cf_a_early["compare"]
    ck.expect("CF-A(t2 续查询) 两策略 i-edge 均增 route",
              {c["frame"]: (c["base_egress"], c["cf_egress"]) for c in cmp_early["left"]}["i-edge"]
              == (["desk"], ["desk", "route"])
              and {c["frame"]: (c["base_egress"], c["cf_egress"]) for c in cmp_early["right"]}["i-edge"]
              == (["desk"], ["desk", "route"]))
    cf_a_bound = scenarios["cf_a_boundary"]
    cmp_bound = cf_a_bound["compare"]
    ck.expect("CF-A(t3 续查询) 左策略出口集合不变", cmp_bound["left"] == [])
    rb = {c["frame"]: (c["base_egress"], c["cf_egress"]) for c in cmp_bound["right"]}
    ck.expect("CF-A(t3 续查询) 右策略 i-during/i-after 增 route",
              rb.get("i-during") == ([], ["route"]) and rb.get("i-after") == ([], ["route"]),
              json.dumps(rb, ensure_ascii=False))

    # CF-B
    cf_b_full = scenarios["cf_b_full"]["compare"]
    for side in SIDES:
        m = {c["frame"]: (c["base_egress"], c["cf_egress"]) for c in cf_b_full[side]}
        ck.expect(f"CF-B 全补报 {side}: i-after/i-other 收敛到 desk",
                  m["i-after"] == (m["i-after"][0], ["desk"]) and m["i-other"] == (m["i-other"][0], ["desk"])
                  and m["i-after"][1] == ["desk"] and m["i-other"][1] == ["desk"],
                  json.dumps(m, ensure_ascii=False))
    cf_b_110 = scenarios["cf_b_110"]["compare"]
    ck.expect("CF-B 仅 VLAN110 只改 i-after",
              sorted(c["frame"] for c in cf_b_110["left"]) == ["i-after"]
              and sorted(c["frame"] for c in cf_b_110["right"]) == ["i-after"])
    cf_b_220 = scenarios["cf_b_220"]["compare"]
    ck.expect("CF-B 仅 VLAN220 只改 i-other",
              sorted(c["frame"] for c in cf_b_220["left"]) == ["i-other"]
              and sorted(c["frame"] for c in cf_b_220["right"]) == ["i-other"])

    # 凭据
    for name, receipt in scenarios["receipts"].items():
        ok = verify(receipt)["valid"]
        ck.expect(f"凭据可复算 {name}", ok, receipt["fingerprint"])
    return ck.results


# ---------------------------------------------------------------- 主流程

def main() -> int:
    INPUTS_DIR.mkdir(parents=True, exist_ok=True)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    RECEIPT_DIR.mkdir(parents=True, exist_ok=True)

    base_doc = load_base()
    write_input(INPUTS_DIR / "incident.base.json", base_doc)

    # CF-A canonical 与矩阵
    cf_a_early_doc = build_cf_a(base_doc, 2, 1, "cf-a-q-renew-t2", "CF-A 续查询@t2 提前于 t3 到期边界")
    cf_a_bound_doc = build_cf_a(base_doc, 3, 1, "cf-a-q-renew-t3", "CF-A 续查询@t3 到期后首事件")
    write_input(INPUTS_DIR / "incident.cf-a-router-renew-early.json", cf_a_early_doc)
    write_input(INPUTS_DIR / "incident.cf-a-router-renew-boundary.json", cf_a_bound_doc)

    a_matrix_specs = [
        ("CF-A-@t1.seq0", build_cf_a(base_doc, 1, 0, "cf-a-q-matrix-t1", "matrix t1")),
        ("CF-A-@t2.seq1（canonical early）", cf_a_early_doc),
        ("CF-A-@t3.seq1（canonical boundary）", cf_a_bound_doc),
        ("CF-A-@t4.seq2", build_cf_a(base_doc, 4, 2, "cf-a-q-matrix-t4", "matrix t4")),
    ]

    # CF-B variants
    cf_b_110_doc = build_cf_b(base_doc, (110,), "仅 VLAN110 立即补报")
    cf_b_220_doc = build_cf_b(base_doc, (220,), "仅 VLAN220 立即补报")
    cf_b_full_doc = build_cf_b(base_doc, (110, 220), "两 VLAN 均立即补报（canonical）")
    write_input(INPUTS_DIR / "incident.cf-b-desk-110.json", cf_b_110_doc)
    write_input(INPUTS_DIR / "incident.cf-b-desk-220.json", cf_b_220_doc)
    write_input(INPUTS_DIR / "incident.cf-b-desk-immediate.json", cf_b_full_doc)

    base_study = run_study(base_doc)
    dump_json(OUT_DIR / "baseline-study.json", base_study)

    scenario_docs = {
        "cf_a_early": ("CF-A 提前续上路由器资格（续查询 @tick2.seq1，route/110）", cf_a_early_doc),
        "cf_a_boundary": ("CF-A 路由器资格边界续期（续查询 @tick3.seq1，route/110）", cf_a_bound_doc),
        "cf_b_110": ("CF-B 重连后立即补报（仅 desk/110 @tick5）", cf_b_110_doc),
        "cf_b_220": ("CF-B 重连后立即补报（仅 desk/220 @tick5）", cf_b_220_doc),
        "cf_b_full": ("CF-B 重连后立即补报（desk 同时补 110/220 @tick5）", cf_b_full_doc),
    }
    scenarios = {}
    for key, (title, doc) in scenario_docs.items():
        study = run_study(doc)
        dump_json(OUT_DIR / f"{key}-study.json", study)
        scenarios[key] = dict(title=title, doc=doc, study=study, compare=compare_studies(base_study, study))

    a_matrix = []
    for name, doc in a_matrix_specs:
        study = run_study(doc)
        a_matrix.append(dict(name=name,
                              edit="在原事件流中仅增加一条 query(id 见输入)：port=route, vlan=110；策略与镜像观测不变",
                              compare=compare_studies(base_study, study)))
    b_matrix = [
        dict(name="CF-B 仅 VLAN110", edit="仅插入 desk/110 report（tick5，i-up 之后、帧之前），tick5 帧 seq 顺延",
             compare=scenarios["cf_b_110"]["compare"]),
        dict(name="CF-B 仅 VLAN220", edit="仅插入 desk/220 report（tick5），tick5 帧 seq 顺延",
             compare=scenarios["cf_b_220"]["compare"]),
        dict(name="CF-B 两 VLAN（canonical）", edit="插入 desk/110 与 desk/220 两条 report（tick5），tick5 帧 seq 顺延",
             compare=scenarios["cf_b_full"]["compare"]),
    ]

    # 凭据（基线 + canonical 三件）
    receipts = {}
    for name, doc in [("incident.base", base_doc),
                     ("cf-a-router-renew-early", cf_a_early_doc),
                     ("cf-a-router-renew-boundary", cf_a_bound_doc),
                     ("cf-b-desk-immediate", cf_b_full_doc)]:
        rcpt = seal(load_workbench(doc))
        receipts[name] = rcpt
        dump_json(RECEIPT_DIR / f"{name}.receipt.json", rcpt)

    checks = run_self_checks(base_doc, base_study, dict(
        cf_a_early=scenarios["cf_a_early"], cf_a_boundary=scenarios["cf_a_boundary"],
        cf_b_110=scenarios["cf_b_110"], cf_b_220=scenarios["cf_b_220"],
        cf_b_full=scenarios["cf_b_full"], receipts=receipts))

    comparison_json = dict(
        ruleset=RULESET, base_source="examples/incident.json",
        baseline=dict(
            egress={side: egress_map(base_study, side) for side in SIDES},
            modes={side: mode_map(base_study, side) for side in SIDES},
            deviations={side: deviation_rows(base_study, side) for side in SIDES},
        ),
        cf_a_matrix=a_matrix, cf_b_matrix=b_matrix,
        canonical={k: scenarios[k]["compare"] for k in
                   ("cf_a_early", "cf_a_boundary", "cf_b_110", "cf_b_220", "cf_b_full")},
        self_checks=checks,
    )
    dump_json(OUT_DIR / "comparison.json", comparison_json)

    # Markdown 报告
    md = []
    md.append("# incident 交班诊断 · 自动生成对照报告")
    md.append("")
    md.append(f"由 `diagnosis/replay_diagnosis.py` 基于规则版本 `{RULESET}` 生成；所有数字均可由脚本或 HTTP 接口复算。")
    md.append("")
    md.append(render_baseline_tables(base_doc, base_study))
    md.append(render_timeline(base_study))
    md.append(render_delta_section("3. CF-A 对照矩阵：提前续上上联（route/110）路由器资格", a_matrix))
    md.append(render_delta_section("4. CF-B 对照矩阵：重连后立即补报 desk", b_matrix))
    md.append("## 5. 内置事实自检")
    md.append("")
    md.append(md_table(["自检项", "结果", "明细"],
                       [[c["name"], "通过" if c["ok"] else "失败", c["detail"]] for c in checks]))
    md.append("")
    (OUT_DIR / "comparison.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    (OUT_DIR / "self-check.txt").write_text(
        "\n".join(f"[{'PASS' if c['ok'] else 'FAIL'}] {c['name']} {c['detail']}" for c in checks) + "\n",
        encoding="utf-8")

    print(f"[ok] 输入写入 {INPUTS_DIR.relative_to(ROOT)}（{len(list(INPUTS_DIR.glob('*.json')))} 份）")
    print(f"[ok] 产物写入 {OUT_DIR.relative_to(ROOT)}")
    print(f"[ok] 凭据写入 {RECEIPT_DIR.relative_to(ROOT)}（{len(receipts)} 份，全部 verify 通过）")
    for c in checks:
        print(f"[{'PASS' if c['ok'] else 'FAIL'}] {c['name']}")
    print(f"\n共 {len(checks)} 项自检全部通过。")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except AssertionError as exc:
        print(f"[FATAL] {exc}", file=sys.stderr)
        raise SystemExit(1)

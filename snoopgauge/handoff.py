"""跨两段录制的上联交接核对。

两台交换机各自的录制使用独立刻度与事件编号。本模块把一份双录交接记录
（上游侧、下游侧各一条标准录制加策略与镜像证据，外加对齐参数）放到一起：

* 对齐参数标出上联端口、VLAN 重标对应、整段固定时钟偏移的允许区间、
  可接受单跳延时，以及下游采全所有入口的时段；
* 对区间内每个整数偏移，在「身份键相同（映射后 VLAN、组、源、长度）且
  延时落在允许范围」的候选边上求基数最大的一对一配对（一份副本最多认领一次）；
* 汇总所有偏移及其最优配对，对每个上游数据报给出四类结论之一，并保留
  两边事件与端口证据的可回查引用。

时间约定（刻度均为整数）：

    下游到达刻度 td = 上游发出刻度 tu + 固定偏移 o + 单跳延时 d
    其中 0 <= d <= max_delay。

故偏移 o 下的候选边满足 0 <= td - tu - o <= max_delay。
"""

import sys
from dataclasses import dataclass

from .fields import InputError, integer, record, token, vector
from .policy import parse_policy
from .recording import parse_recording
from .replay import Replay
from .sightings import parse_observation
from .snapshot import closing_state
from .verdict import attach_evidence

# Kuhn 增广路径在极端重复副本下可能超过默认递归深度。
sys.setrecursionlimit(20000)

SCHEMA = 'snoopgauge-handoff-1'

# 偏移区间按整刻逐一枚举，限制跨度以保证有界计算。
OFFSET_BOUND = 100_000
MAX_OFFSET_SPREAD = 2000
MAX_DELAY = 10_000
MAX_CAPTURE_WINDOWS = 64

CATEGORY_NOT_UPLINKED = 'upstream-not-uplinked'
CATEGORY_SUPPORTED = 'handoff-supported'
CATEGORY_NOT_FOUND = 'not-found-covered'
CATEGORY_INCONCLUSIVE = 'inconclusive'

CATEGORY_LABELS = {
    CATEGORY_NOT_UPLINKED: '上游未预测从上联发出',
    CATEGORY_SUPPORTED: '证据支持交接',
    CATEGORY_NOT_FOUND: '采全可比时段未见交接',
    CATEGORY_INCONCLUSIVE: '偏移或覆盖不足，不能定论',
}

CATEGORY_ORDER = (
    CATEGORY_SUPPORTED,
    CATEGORY_NOT_FOUND,
    CATEGORY_NOT_UPLINKED,
    CATEGORY_INCONCLUSIVE,
)


@dataclass(frozen=True)
class Side:
    recording: object
    policy: object
    observation: object


@dataclass(frozen=True)
class CaptureWindow:
    start: int
    end: int
    ident: str | None = None

    def contains_interval(self, begin, finish):
        """整数刻度闭区间 [begin, finish] 是否完全落在半开窗口 [start, end)。"""
        return self.start <= begin and finish < self.end

    def overlaps_interval(self, begin, finish):
        return self.start <= finish and begin < self.end

    def document(self):
        return dict(id=self.ident, start=self.start, end=self.end)


@dataclass(frozen=True)
class Alignment:
    upstream_port: str
    downstream_port: str
    vlan_map: dict
    offset_lo: int
    offset_hi: int
    max_delay: int
    capture_windows: tuple

    @property
    def offsets(self):
        return range(self.offset_lo, self.offset_hi + 1)

    def document(self):
        return dict(
            upstream_port=self.upstream_port,
            downstream_port=self.downstream_port,
            vlan_map={str(vu): vd for vu, vd in sorted(self.vlan_map.items())},
            offset_range=[self.offset_lo, self.offset_hi],
            offsets=list(self.offsets),
            max_delay=self.max_delay,
            capture_windows=[w.document() for w in self.capture_windows],
        )


@dataclass(frozen=True)
class HandoffCase:
    title: str
    upstream: Side
    downstream: Side
    alignment: Alignment


def parse_side(value, label):
    row = record(value, label, ('recording', 'policy', 'observation'))
    recording = parse_recording(row['recording'])
    policy = parse_policy(row['policy'], recording.topology)
    observation = parse_observation(row['observation'], recording)
    return Side(recording, policy, observation)


def _parse_vlan_map(value, up_recording, dn_recording, up_port, dn_port):
    if not isinstance(value, dict) or not value:
        raise InputError('VLAN 对应关系必须是非空对象，形如 {"110": 310}')
    mapping = {}
    for raw_key, raw_value in value.items():
        if not isinstance(raw_key, str) or not raw_key.isdigit():
            raise InputError('VLAN 对应关系的键必须是 VLAN 编号字符串')
        upstream_vlan = integer(int(raw_key), '上游 VLAN 对应键', 1, 4094)
        downstream_vlan = integer(raw_value, '下游 VLAN 对应值', 1, 4094)
        if upstream_vlan in mapping:
            raise InputError(f'上游 VLAN {upstream_vlan} 的对应关系重复')
        up_lanes = up_recording.topology.lanes
        dn_lanes = dn_recording.topology.lanes
        if upstream_vlan not in up_lanes or up_port not in up_lanes[upstream_vlan]:
            raise InputError(
                f'上游 VLAN {upstream_vlan} 不含标出的上联端口 {up_port}，无法建立重标对应')
        if downstream_vlan not in dn_lanes or dn_port not in dn_lanes[downstream_vlan]:
            raise InputError(
                f'下游 VLAN {downstream_vlan} 不含标出的下联入口 {dn_port}，无法建立重标对应')
        mapping[upstream_vlan] = downstream_vlan
    return dict(sorted(mapping.items()))


def parse_alignment(value, upstream, downstream):
    row = record(value, '对齐参数',
                 ('upstream_port', 'downstream_port', 'vlan_map',
                  'offset_range', 'max_delay', 'capture_windows'),
                 ('note',))
    up_port = upstream.recording.topology.require_port(
        token(row['upstream_port'], '上游上联端口'))
    dn_port = downstream.recording.topology.require_port(
        token(row['downstream_port'], '下游采全入口端口'))
    vlan_map = _parse_vlan_map(row['vlan_map'], upstream.recording,
                               downstream.recording, up_port, dn_port)
    bounds = vector(row['offset_range'], '偏移范围', 2, 2)
    offset_lo = integer(bounds[0], '偏移下限', -OFFSET_BOUND, OFFSET_BOUND)
    offset_hi = integer(bounds[1], '偏移上限', -OFFSET_BOUND, OFFSET_BOUND)
    if offset_lo > offset_hi:
        raise InputError('偏移范围下限不得大于上限')
    if offset_hi - offset_lo > MAX_OFFSET_SPREAD:
        raise InputError(f'偏移范围最多枚举 {MAX_OFFSET_SPREAD + 1} 个整刻偏移')
    max_delay = integer(row['max_delay'], '单跳延时上限', 0, MAX_DELAY)
    windows = []
    seen_ids = set()
    for item in vector(row['capture_windows'], '下游采全入口时段', MAX_CAPTURE_WINDOWS, 0):
        win = record(item, '采全时段', ('start', 'end'), ('id',))
        start = integer(win['start'], '采全起点', 0, downstream.recording.ticks - 1)
        end = integer(win['end'], '采全终点', 1, downstream.recording.ticks)
        if end <= start:
            raise InputError('下游采全入口时段的结束刻度必须晚于开始刻度')
        ident = token(win['id'], '采全时段编号') if 'id' in win else None
        if ident is not None:
            if ident in seen_ids:
                raise InputError(f'采全时段编号 {ident} 重复')
            seen_ids.add(ident)
        windows.append(CaptureWindow(start, end, ident))
    return Alignment(up_port, dn_port, vlan_map, offset_lo, offset_hi,
                    max_delay, tuple(sorted(windows, key=lambda w: (w.start, w.end))))


def load_handoff(value):
    row = record(value, '双录交接记录', ('upstream', 'downstream', 'alignment'), ('title',))
    title = row.get('title', '双录交接核对')
    if not isinstance(title, str) or not 1 <= len(title.strip()) <= 80 or \
            any(ord(c) < 32 or 0xd800 <= ord(c) <= 0xdfff for c in title):
        raise InputError('交接记录标题必须含 1 至 80 个有效字符')
    upstream = parse_side(row['upstream'], '上游录制')
    downstream = parse_side(row['downstream'], '下游录制')
    alignment = parse_alignment(row['alignment'], upstream, downstream)
    return HandoffCase(title.strip(), upstream, downstream, alignment)


def run_side(side):
    replay = Replay(side.recording, side.policy).run()
    attach_evidence(replay.frames, side.observation)
    return dict(frames=replay.frames, journal=replay.journal,
                closing=closing_state(replay))


def ordered_frames(run):
    return sorted(run['frames'].values(), key=lambda f: (f['tick'], f['seq'], f['id']))


def identity_key(frame):
    return frame['group'], frame['source'], frame['octets']


def maximum_matching(left, adjacency, right_order=None):
    """确定性基数最大一对一匹配（Kuhn 增广）。

    left 按固定顺序处理；adjacency[u] 为按右方固定顺序排好的候选列表。
    返回 (left->right, right->left)。
    """
    match_left = {}
    match_right = {}

    def augment(u, visited):
        for d in adjacency.get(u, ()):
            if d in visited:
                continue
            visited.add(d)
            occupant = match_right.get(d)
            if occupant is None or augment(occupant, visited):
                match_right[d] = u
                match_left[u] = d
                return True
        return False

    for u in left:
        augment(u, set())
    return match_left, match_right


def reverse_matching(left, adjacency):
    """用相反的处理/候选顺序再求一个最优匹配，用于暴露同基数下的配对替代。"""
    reversed_adj = {u: list(reversed(neighbours)) for u, neighbours in adjacency.items()}
    match_left, _ = maximum_matching(list(reversed(left)), reversed_adj)
    return match_left


def build_offset_run(case, up_frames, dn_uplink, up_gated, offset):
    """构造单个偏移下的候选边与最优配对。

    up_gated: 已确认上联口预测转发且 VLAN 有对应关系的上游帧列表。
    dn_uplink: 下游录制中从标出的下联入口收到的全部帧（已按位置排序）。
    """
    alignment = case.alignment
    # 下游候选按 (映射后 VLAN, 身份键) 分桶，并保留按刻度排序的列表。
    buckets = {}
    for d in dn_uplink:
        buckets.setdefault((d['vlan'], identity_key(d)), []).append(d)
    for items in buckets.values():
        items.sort(key=lambda f: (f['tick'], f['seq'], f['id']))

    edges = []
    adjacency = {u['id']: [] for u in up_gated}
    edge_facts = {}
    for u in up_gated:
        mapped_vlan = alignment.vlan_map[u['vlan']]
        begin = u['tick'] + offset
        finish = begin + alignment.max_delay
        for d in buckets.get((mapped_vlan, identity_key(u)), ()):
            if not (begin <= d['tick'] <= finish):
                continue
            delay = d['tick'] - begin
            if not 0 <= delay <= alignment.max_delay:
                continue
            edge = dict(up=u['id'], down=d['id'], offset=offset, delay=delay,
                        vlan_up=u['vlan'], vlan_down=mapped_vlan,
                        group=u['group'], source=u['source'], octets=u['octets'])
            edges.append(edge)
            adjacency[u['id']].append(d['id'])
            edge_facts[(u['id'], d['id'])] = edge
    for neighbours in adjacency.values():
        neighbours.sort()

    left_ids = [u['id'] for u in up_gated]
    match_left, match_right = maximum_matching(left_ids, adjacency)
    alt_left = reverse_matching(left_ids, adjacency)
    canonical_pairs = [edge_facts[(u, match_left[u])] for u in left_ids if u in match_left]
    alternative_pairs = [
        edge_facts[(u, alt_left[u])] for u in left_ids if u in alt_left and alt_left[u] != match_left.get(u)
    ]
    pairs_vary = any(alt_left.get(u) != match_left.get(u) for u in left_ids)

    return dict(
        offset=offset,
        candidate_edges=len(edges),
        max_pairs=len(match_left),
        pairs=canonical_pairs,
        matched_upstream=[u for u in left_ids if u in match_left],
        matched_downstream=[d for d in sorted(match_right)],
        alternative_pairs=alternative_pairs,
        pairing_varies=pairs_vary,
        _edge_facts=edge_facts,
        _match_left=match_left,
        _match_right=match_right,
        _adjacency=adjacency,
    )


def coverage_for(alignment, tick, offset):
    begin = tick + offset
    finish = begin + alignment.max_delay
    contained = [w.ident or f'window-{w.start}-{w.end}'
                 for w in alignment.capture_windows if w.contains_interval(begin, finish)]
    overlapping = [w.ident or f'window-{w.start}-{w.end}'
                   for w in alignment.capture_windows if w.overlaps_interval(begin, finish)]
    return dict(begin=begin, finish=finish, covered=bool(contained),
                windows=contained, overlapping=overlapping)


def _uplink_row(frame, port):
    return next(row for row in frame['ports'] if row['port'] == port)


def build_verdicts(case, up_run, dn_run, up_frames, dn_uplink, runs):
    alignment = case.alignment
    run_by_offset = {run['offset']: run for run in runs}
    verdicts = []

    for u in up_frames:
        uplink_row = _uplink_row(u, alignment.upstream_port)
        base = dict(
            upstream=u['id'], tick=u['tick'], seq=u['seq'],
            ingress=u['port'], vlan=u['vlan'],
            vlan_mapped=alignment.vlan_map.get(u['vlan']),
            group=u['group'], source=u['source'], octets=u['octets'],
            mode=u['mode'], uplink=uplink_row,
        )
        same_key_downstream = [
            d['id'] for d in dn_uplink
            if d['group'] == u['group'] and d['source'] == u['source']
            and d['octets'] == u['octets']
        ]

        # 第一类：上游回放根本没有把该数据报预测为从上联口发出。
        if not uplink_row['forward']:
            verdicts.append(dict(
                **base,
                category=CATEGORY_NOT_UPLINKED,
                reason=uplink_row['reason'],
                basis=f"上游在 {u['tick']}.{u['seq']} 从 {u['port']} 录入 {u['id']}，"
                      f"逐端口裁决中上联口 {alignment.upstream_port} 为「{uplink_row['reason']}」，"
                      '出口集合不含该上联口，因此不进入跨录配对。',
                scenarios=[], partner_changes=False, cross_offset_stable=True,
                same_key_downstream=same_key_downstream,
                representative=None,
            ))
            continue

        # 上联预测发出，但该 VLAN 没有标出重标对应关系。
        if u['vlan'] not in alignment.vlan_map:
            verdicts.append(dict(
                **base,
                category=CATEGORY_INCONCLUSIVE,
                reason='vlan-unmapped',
                basis=f"上游帧 {u['id']} 位于 VLAN {u['vlan']}，但对齐参数未给出到下游 VLAN 的对应，"
                      '无法把两份录制的同一数据报对齐。',
                scenarios=[], partner_changes=False, cross_offset_stable=False,
                same_key_downstream=same_key_downstream, representative=None,
            ))
            continue

        scenarios = []
        paired_offsets = []
        partners = {}
        for offset in alignment.offsets:
            run = run_by_offset[offset]
            partner = run['_match_left'].get(u['id'])
            edge = run['_edge_facts'].get((u['id'], partner)) if partner else None
            degree = len(run['_adjacency'].get(u['id'], ()))
            cov = coverage_for(alignment, u['tick'], offset)
            status = 'paired' if partner else ('competed' if degree else 'none')
            scenario = dict(
                offset=offset, status=status, partner=partner,
                delay=edge['delay'] if edge else None,
                candidate_degree=degree,
                coverage=cov,
            )
            scenarios.append(scenario)
            if partner:
                paired_offsets.append(offset)
                partners[offset] = partner

        all_offsets = list(alignment.offsets)
        partner_set = set(partners.values())
        partner_changes = len(partner_set) > 1
        competed_offsets = [s['offset'] for s in scenarios if s['status'] == 'competed']
        fully_covered_all = all(s['coverage']['covered'] for s in scenarios)

        if len(paired_offsets) == len(all_offsets):
            category = CATEGORY_SUPPORTED
            reason = 'all-offsets-paired'
            stable = True
            # 代表配对取延时最小（时序最紧）的一个，便于回查下游事件。
            representative = min(
                (s for s in scenarios if s['partner']),
                key=lambda s: (s['delay'], abs(s['offset']), s['offset']))
            basis = (f'在允许的全部 {len(all_offsets)} 个整刻偏移下，{u["id"]} 都被某个基数最大的'
                     '一对一配对认领；' +
                     ('不同偏移下认领的下游副本发生变化，但交接结论一致。' if partner_changes
                      else f'配对的下游副本始终是 {representative["partner"]}。'))
        elif paired_offsets:
            category = CATEGORY_INCONCLUSIVE
            reason = 'offset-consistency'
            stable = False
            representative = None
            basis = (f'偏移 {paired_offsets} 下 {u["id"]} 能被最优配对认领，'
                     f'但偏移 {[o for o in all_offsets if o not in paired_offsets]} 下不能；'
                     '整段偏移是固定的，偏移范围未收敛到单一值，是否交接随偏移改变。')
        elif competed_offsets:
            category = CATEGORY_INCONCLUSIVE
            reason = 'one-to-one-claim'
            stable = False
            representative = None
            basis = (f'偏移 {competed_offsets} 下存在同键候选，但一对一最大配对把副本名额让给了'
                     '其他重复报文；同一副本不能被重复认领，无法确定本帧对应哪一份下游录制。')
        elif fully_covered_all:
            category = CATEGORY_NOT_FOUND
            reason = 'absent-in-full-capture'
            stable = True
            representative = None
            basis = ('上游裁决预测该帧从上联口发出，且在允许的每个偏移下，'
                     '可接受延时对应的下游到达区间都完整落在「采全入口」时段内；'
                     '但所有偏移的最优配对都找不到下游上联入口的同键报文。')
        else:
            uncovered = [s['offset'] for s in scenarios if not s['coverage']['covered']]
            category = CATEGORY_INCONCLUSIVE
            reason = 'coverage-insufficient'
            stable = False
            representative = None
            basis = (f'所有偏移下都没有配对；偏移 {uncovered} 的预期到达区间未被下游采全入口时段'
                     '完整覆盖，缺采不能等同于未交接。')

        verdicts.append(dict(
            **base,
            category=category, reason=reason, basis=basis,
            scenarios=scenarios, partner_by_offset={str(o): p for o, p in partners.items()},
            paired_offsets=paired_offsets,
            partner_changes=partner_changes,
            cross_offset_stable=stable,
            same_key_downstream=same_key_downstream,
            representative=(dict(offset=representative['offset'],
                                 down=representative['partner'],
                                 delay=representative['delay'])
                            if representative else None),
        ))

    return verdicts


def build_downstream_uplink(case, dn_uplink, runs, verdicts):
    run_by_offset = {run['offset']: run for run in runs}
    rows = []
    for d in dn_uplink:
        matches = []
        for offset in case.alignment.offsets:
            run = run_by_offset[offset]
            u = run['_match_right'].get(d['id'])
            if u:
                edge = run['_edge_facts'][(u, d['id'])]
                matches.append(dict(offset=offset, upstream=u, delay=edge['delay']))
        same_key_up = []
        for v in verdicts:
            if d['group'] == v['group'] and d['source'] == v['source'] and d['octets'] == v['octets']:
                same_key_up.append(dict(upstream=v['upstream'], category=v['category'],
                                        uplink_forward=bool(v['uplink']['forward']),
                                        reason=v['reason']))
        ever = bool(matches)
        if ever:
            unclaimed_reason = None
        elif any(item['category'] == CATEGORY_NOT_UPLINKED for item in same_key_up):
            unclaimed_reason = 'upstream-not-uplinked'
        elif same_key_up:
            unclaimed_reason = 'no-timing-or-claim'
        else:
            unclaimed_reason = 'no-key-match'
        rows.append(dict(
            downstream=d['id'], tick=d['tick'], seq=d['seq'], port=d['port'],
            vlan=d['vlan'], group=d['group'], source=d['source'], octets=d['octets'],
            mode=d['mode'], uplink_row=_uplink_row(d, case.alignment.downstream_port),
            matches=matches, ever_matched=ever,
            same_key_upstream=same_key_up, unclaimed_reason=unclaimed_reason,
        ))
    return rows


def side_report(side, run):
    return dict(
        title=side.recording.title, ticks=side.recording.ticks,
        topology=side.recording.topology.document(),
        frames=run['frames'], journal=run['journal'], closing=run['closing'],
    )


def report(case):
    up_run = run_side(case.upstream)
    dn_run = run_side(case.downstream)
    up_frames = ordered_frames(up_run)
    dn_frames = ordered_frames(dn_run)
    alignment = case.alignment
    dn_uplink = [f for f in dn_frames if f['port'] == alignment.downstream_port]

    up_gated = []
    for u in up_frames:
        row = _uplink_row(u, alignment.upstream_port)
        if row['forward'] and u['vlan'] in alignment.vlan_map:
            up_gated.append(u)

    runs = [build_offset_run(case, up_frames, dn_uplink, up_gated, offset)
            for offset in alignment.offsets]
    verdicts = build_verdicts(case, up_run, dn_run, up_frames, dn_uplink, runs)
    downstream_uplink = build_downstream_uplink(case, dn_uplink, runs, verdicts)

    # 输出前去掉内部匹配结构，只保留可序列化事实。
    offset_runs = []
    for run in runs:
        offset_runs.append(dict(
            offset=run['offset'], candidate_edges=run['candidate_edges'],
            max_pairs=run['max_pairs'], pairs=run['pairs'],
            matched_upstream=run['matched_upstream'],
            matched_downstream=run['matched_downstream'],
            alternative_pairs=run['alternative_pairs'],
            pairing_varies=run['pairing_varies'],
        ))

    counts = {code: 0 for code in CATEGORY_LABELS}
    partner_change_cases = 0
    ambiguous_runs = sum(1 for run in runs if run['pairing_varies'])
    for verdict in verdicts:
        counts[verdict['category']] += 1
        partner_change_cases += int(verdict['partner_changes'])
    best = max(offset_runs, key=lambda r: (r['max_pairs'], -abs(r['offset']))) if offset_runs else None
    resolved = counts[CATEGORY_SUPPORTED] + counts[CATEGORY_NOT_FOUND] + counts[CATEGORY_NOT_UPLINKED]

    return dict(
        schema=SCHEMA,
        title=case.title,
        convention='下游刻度 = 上游刻度 + 偏移 + 单跳延时；偏移按整刻枚举，延时含 0 与上限。',
        alignment=alignment.document(),
        upstream=side_report(case.upstream, up_run),
        downstream=side_report(case.downstream, dn_run),
        offset_runs=offset_runs,
        verdicts=[_public_verdict(v) for v in verdicts],
        downstream_uplink=downstream_uplink,
        summary=dict(
            upstream_frames=len(up_frames),
            downstream_frames=len(dn_frames),
            downstream_uplink_frames=len(dn_uplink),
            offsets=len(offset_runs),
            categories=counts,
            category_labels=CATEGORY_LABELS,
            partner_change_cases=partner_change_cases,
            pairing_varying_offsets=ambiguous_runs,
            best_offset=best['offset'] if best else None,
            best_max_pairs=best['max_pairs'] if best else 0,
            resolved=resolved,
            unresolved=counts[CATEGORY_INCONCLUSIVE],
            all_conclusive=counts[CATEGORY_INCONCLUSIVE] == 0,
        ),
    )


def _public_verdict(verdict):
    return dict(verdict)


def analyze_document(value):
    return report(load_handoff(value))

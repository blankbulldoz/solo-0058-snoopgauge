"""补采计划：在录制刻度、链路代次和同刻并发额度内求最高权重的镜像安排。

每路 (VLAN, 端口) 连续开启构成一段窗口：首刻预热花额度但不产生证据，
后续刻度才能核验报文。端口掉线期间不可开启，恢复后的新代次必须重新预热。
一项补采目标的指定出口全部核验（含已有镜像覆盖）才得分，一段窗口可服务多项目标。
"""

from dataclasses import dataclass

from . import RULESET
from .fields import InputError, integer, record, token, unique, vector
from .workbench import load_workbench

MAX_CHANNELS = 2
MAX_TARGETS = 16
MAX_OUTLETS = 12
EXHAUSTIVE_LIMIT = 12

BLOCKER_TEXT = {'port-down': '端口掉线期间不可开启', 'first-up': '链路恢复首刻没有更早刻度可预热'}
STATUS_TEXT = {'covered': '已有镜像即得分', 'scheduled': '已排入补采窗口',
               'budget': '增加总额度后可完成', 'physical': '物理可用性不足',
               'contention': '同刻并发超过两路'}


@dataclass(frozen=True)
class Need:
    frame: str
    vlan: int
    port: str
    tick: int
    generation: int


@dataclass(frozen=True)
class Target:
    id: str
    frame: str
    tick: int
    weight: int
    needs: tuple
    blockers: tuple
    outlets: tuple


@dataclass(frozen=True)
class Session:
    vlan: int
    port: str
    generation: int
    start: int
    end: int

    @property
    def spend(self):
        return self.end - self.start

    def evidences(self, tick):
        return self.start < tick < self.end


def link_generations(recording):
    """返回 {端口: [(代次, 起点, 终点)]}，每个区间 [起点, 终点) 内链路在该刻度结束时为开启。"""
    up = dict(recording.topology.initial_links)
    generation = {port: 0 for port in up}
    start = {port: 0 for port, enabled in up.items() if enabled}
    windows = {port: [] for port in up}
    for event in recording.events:
        if event.kind not in ('up', 'down'):
            continue
        port = event.port
        enabled = event.kind == 'up'
        if enabled == up[port]:
            continue
        if enabled:
            generation[port] += 1
            start[port] = event.tick
        else:
            windows[port].append((generation[port], start[port], event.tick))
        up[port] = enabled
    for port, enabled in up.items():
        if enabled:
            windows[port].append((generation[port], start[port], recording.ticks))
    return windows


def _bits(mask):
    while mask:
        low = mask & -mask
        yield low.bit_length() - 1
        mask -= low


def _merge(targets, mask):
    merged = {}
    for index in _bits(mask):
        for need in targets[index].needs:
            merged.setdefault((need.vlan, need.port, need.generation), set()).add(need.tick)
    return merged


def _sessions(merged, generations):
    """把同一代次内连续的证据刻度合并为一段窗口，断开的刻度各自重新预热。"""
    sessions = []
    for vlan, port, gen in sorted(merged):
        ticks = sorted(merged[(vlan, port, gen)])
        first = previous = ticks[0]
        for tick in ticks[1:] + [None]:
            if tick is not None and tick == previous + 1:
                previous = tick
                continue
            session = Session(vlan, port, gen, first - 1, previous + 1)
            sessions.append(session)
            if tick is not None:
                first = previous = tick
    return sessions


def _peak(sessions, ticks):
    sweep = [0] * (ticks + 1)
    for session in sessions:
        sweep[session.start] += 1
        sweep[session.end] -= 1
    active = peak = 0
    for tick in range(ticks):
        active += sweep[tick]
        peak = max(peak, active)
    return peak


def _evaluate(targets, generations, ticks, mask, cache):
    if mask not in cache:
        sessions = _sessions(_merge(targets, mask), generations)
        cache[mask] = (sum(session.spend for session in sessions), _peak(sessions, ticks), sessions)
    return cache[mask]


def _id_tuple(targets, mask):
    return tuple(sorted(targets[index].id for index in _bits(mask)))


def optimize(targets, generations, ticks, budget):
    """分支定界求权重最高的目标子集；budget 为 None 时只受物理与并发限制。"""
    order = sorted(range(len(targets)), key=lambda index: (-targets[index].weight, targets[index].id))
    suffix = [0] * (len(targets) + 1)
    for pos in range(len(targets) - 1, -1, -1):
        suffix[pos] = suffix[pos + 1] + targets[order[pos]].weight
    cache = {}
    best = dict(score=-1, cost=None, mask=0)

    def better(score, cost, mask):
        if score != best['score']:
            return score > best['score']
        if best['cost'] is None or cost != best['cost']:
            return best['cost'] is None or cost < best['cost']
        return _id_tuple(targets, mask) < _id_tuple(targets, best['mask'])

    stats = dict(nodes=0, evaluated=0)

    def dfs(pos, mask, score):
        stats['nodes'] += 1
        if score + suffix[pos] < best['score']:
            return
        if pos == len(targets):
            cost = peak = 0
            if mask:
                cost, peak, _ = _evaluate(targets, generations, ticks, mask, cache)
            if peak <= MAX_CHANNELS and (budget is None or cost <= budget) and better(score, cost, mask):
                best.update(score=score, cost=cost, mask=mask)
            return
        index = order[pos]
        if not targets[index].blockers:
            candidate = mask | (1 << index)
            cost, peak, _ = _evaluate(targets, generations, ticks, candidate, cache)
            stats['evaluated'] += 1
            if peak <= MAX_CHANNELS and (budget is None or cost <= budget):
                dfs(pos + 1, candidate, score + targets[index].weight)
        dfs(pos + 1, mask, score)

    dfs(0, 0, 0)
    return best, stats, cache


def exhaustive(targets, generations, ticks, budget):
    """独立全枚举复核：不做任何剪枝，逐子集重算，供值班交接核对最优总分。"""
    best = dict(score=-1, cost=None, mask=0)
    for mask in range(1 << len(targets)):
        if any(targets[index].blockers for index in _bits(mask)):
            continue
        sessions = _sessions(_merge(targets, mask), generations)
        cost, peak = sum(session.spend for session in sessions), _peak(sessions, ticks)
        if peak > MAX_CHANNELS or (budget is not None and cost > budget):
            continue
        score = sum(targets[index].weight for index in _bits(mask))
        if score > best['score'] or (score == best['score'] and
                                     (best['cost'] is None or cost < best['cost'])) or (
                score == best['score'] and cost == best['cost'] and _id_tuple(targets, mask) < _id_tuple(targets, best['mask'])):
            best = dict(score=score, cost=cost, mask=mask)
    return best


def _parse_outlet(value, workbench, frame):
    row = record(value, '核验出口', ('vlan', 'port'))
    vlan = integer(row['vlan'], '出口 VLAN', 1, 4094)
    if vlan != frame.data['vlan']:
        raise InputError(f'核验出口必须与数据报 {frame.id} 同属 VLAN {frame.data["vlan"]}')
    port = token(row['port'], '出口端口')
    workbench.recording.topology.require_lane_port(vlan, port)
    return vlan, port


def parse_capture(value):
    row = record(value, '补采请求', ('workbench', 'budget', 'targets'))
    workbench = load_workbench(row['workbench'])
    budget = integer(row['budget'], '补采总额度', 1, 100000)
    generations = link_generations(workbench.recording)
    targets = []
    for item in vector(row['targets'], '补采目标', MAX_TARGETS, 1):
        spec = record(item, '补采目标', ('id', 'frame', 'weight', 'outlets'))
        target_id = token(spec['id'], '补采目标编号')
        frame_id = token(spec['frame'], '数据报编号')
        frame = workbench.recording.frames.get(frame_id)
        if frame is None:
            raise InputError(f'补采目标引用了未知数据报 {frame_id}')
        weight = integer(spec['weight'], '目标权重', 1, 1000)
        outlets = unique([_parse_outlet(entry, workbench, frame)
                          for entry in vector(spec['outlets'], '核验出口', MAX_OUTLETS, 1)], '核验出口')
        needs, blockers = [], []
        for vlan, port in outlets:
            tick = frame.tick
            if workbench.observation.coverage.covering(vlan, port, tick):
                continue
            interval = next((item for item in generations[port] if item[1] <= tick < item[2]), None)
            if interval is None:
                reason = 'port-down'
            elif tick == interval[1]:
                reason = 'first-up'
            else:
                needs.append(Need(frame_id, vlan, port, tick, interval[0]))
                continue
            blockers.append(dict(frame=frame_id, vlan=vlan, port=port, tick=tick, reason=reason,
                                 detail=BLOCKER_TEXT[reason]))
        targets.append(Target(target_id, frame_id, frame.tick, weight, tuple(needs),
                              tuple(blockers), tuple(outlets)))
    unique([target.id for target in targets], '补采目标编号')
    return workbench, budget, tuple(targets), generations


def _conflicts(targets, generations, ticks, base_mask, index):
    merged = _merge(targets, base_mask)
    for need in targets[index].needs:
        merged.setdefault((need.vlan, need.port, need.generation), set()).add(need.tick)
    sessions = _sessions(merged, generations)
    wanted = {need.tick for need in targets[index].needs}
    open_by_tick = [[] for _ in range(ticks)]
    for session in sessions:
        for tick in range(session.start, session.end):
            open_by_tick[tick].append(f'{session.vlan}:{session.port}')
    return [dict(tick=tick, channels=channels) for tick, channels in enumerate(open_by_tick)
            if len(channels) > MAX_CHANNELS and tick in wanted]


def _session_doc(session, targets, mask):
    frames, served = set(), set()
    for index in _bits(mask):
        for need in targets[index].needs:
            if (need.vlan, need.port, need.generation) == (session.vlan, session.port, session.generation) \
                    and session.evidences(need.tick):
                frames.add(need.frame)
                served.add(targets[index].id)
    return dict(vlan=session.vlan, port=session.port, generation=session.generation,
                start=session.start, end=session.end, warmup=session.start,
                evidence_ticks=list(range(session.start + 1, session.end)),
                spend=session.spend, frames=sorted(frames), serves=sorted(served))


def capture_plan(value):
    workbench, budget, targets, generations = parse_capture(value)
    ticks = workbench.recording.ticks
    limited, stats, cache = optimize(targets, generations, ticks, budget)
    unlimited, unlimited_stats, _ = optimize(targets, generations, ticks, None)
    planned = cache[limited['mask']][2] if limited['mask'] else []
    ordered_sessions = sorted(planned, key=lambda session: (session.start, session.vlan, session.port))
    session_docs = [dict(id=f's{position}', **_session_doc(session, targets, limited['mask']))
                    for position, session in enumerate(ordered_sessions, start=1)]

    def covered_by_plan(need):
        return any(session.vlan == need.vlan and session.port == need.port
                   and session.generation == need.generation and session.evidences(need.tick)
                   for session in planned)

    item_docs, statuses = [], {}
    for index, target in enumerate(targets):
        in_limited = bool(limited['mask'] & (1 << index))
        in_unlimited = bool(unlimited['mask'] & (1 << index))
        if not target.needs and not target.blockers:
            status = 'covered'
        elif in_limited:
            status = 'scheduled'
        elif target.blockers:
            status = 'physical'
        elif not in_unlimited:
            status = 'contention'
        else:
            status = 'budget'
        statuses[status] = statuses.get(status, 0) + 1
        missing, outlet_docs = [], []
        for vlan, port in target.outlets:
            blocker = next((row for row in target.blockers if row['vlan'] == vlan and row['port'] == port), None)
            if blocker:
                state = 'missing'
            elif workbench.observation.coverage.covering(vlan, port, target.tick):
                state = 'existing'
            elif in_limited and any(need.vlan == vlan and need.port == port and covered_by_plan(need)
                                    for need in target.needs):
                state = 'scheduled'
            else:
                state = 'missing'
            outlet_docs.append(dict(vlan=vlan, port=port, tick=target.tick, state=state,
                                    reason=blocker['reason'] if blocker else None,
                                    detail=blocker['detail'] if blocker else None))
        for need in target.needs:
            if not in_limited or not covered_by_plan(need):
                reason = 'contention' if status == 'contention' else 'budget' if status == 'budget' else 'unscheduled'
                missing.append(dict(frame=need.frame, vlan=need.vlan, port=need.port, tick=need.tick, reason=reason))
        note = STATUS_TEXT[status]
        extra = {}
        if status == 'budget':
            combined = _merge(targets, limited['mask'] | (1 << index))
            required = sum(session.spend for session in _sessions(combined, generations))
            extra = dict(required_quota=required, shortfall=max(0, required - budget))
        elif status == 'contention':
            extra = dict(conflicts=_conflicts(targets, generations, ticks, unlimited['mask'], index))
        item_docs.append(dict(id=target.id, frame=target.frame, tick=target.tick, weight=target.weight,
                              status=status, note=note, scored=status in ('covered', 'scheduled'),
                              outlets=outlet_docs, blockers=list(target.blockers), missing=missing, **extra))

    proof = dict(ruleset=RULESET, branch_nodes=stats['nodes'], evaluated_masks=stats['evaluated'],
                 unlimited_nodes=unlimited_stats['nodes'], exhaustive=None)
    if len(targets) <= EXHAUSTIVE_LIMIT:
        verified = exhaustive(targets, generations, ticks, budget)
        proof['exhaustive'] = dict(subsets=1 << len(targets), score=verified['score'], cost=verified['cost'],
                                   matches=(verified['score'] == limited['score'] and
                                            verified['cost'] == limited['cost'] and
                                            verified['mask'] == limited['mask']))
    score = sum(targets[index].weight for index in _bits(limited['mask']))
    spent = limited['cost'] or 0
    return dict(
        title=workbench.recording.title,
        ruleset=RULESET,
        totals=dict(budget=budget, spent=spent, remaining=budget - spent, score=score,
                    full_score=sum(target.weight for target in targets),
                    unlimited_score=unlimited['score'], sessions=len(session_docs),
                    peak_channels=_peak(planned, ticks), max_channels=MAX_CHANNELS,
                    missing_needs=sum(len(doc['missing']) for doc in item_docs), statuses=statuses),
        sessions=session_docs,
        items=item_docs,
        proof=proof,
    )

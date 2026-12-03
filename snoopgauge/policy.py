from dataclasses import dataclass

from .fields import InputError, integer, record, token, unique, vector

BASE_SOURCE = 'base'
POLICY_FIELDS = ('member_ttl', 'router_ttl', 'withdraw_wait', 'unknown', 'pinned')


@dataclass(frozen=True)
class Amendment:
    id: str
    vlan: int
    start: int
    end: int
    priority: int
    changes: frozenset
    member_ttl: int | None
    router_ttl: int | None
    withdraw_wait: int | None
    unknown: str | None
    pinned: tuple | None

    def covers(self, vlan, tick):
        return self.vlan == vlan and self.start <= tick < self.end

    def document(self):
        row = dict(id=self.id, vlan=self.vlan, start=self.start, end=self.end, priority=self.priority)
        if self.member_ttl is not None:
            row['member_ttl'] = self.member_ttl
        if self.router_ttl is not None:
            row['router_ttl'] = self.router_ttl
        if self.withdraw_wait is not None:
            row['withdraw_wait'] = self.withdraw_wait
        if self.unknown is not None:
            row['unknown'] = self.unknown
        if self.pinned is not None:
            row['pinned'] = [dict(vlan=vlan, port=port) for vlan, port in self.pinned]
        return row


@dataclass(frozen=True)
class Policy:
    member_ttl: int
    router_ttl: int
    withdraw_wait: int
    unknown: str
    pinned: frozenset
    amendments: tuple = ()
    base_document: dict | None = None

    def document(self):
        if self.base_document is not None:
            return dict(base=self.base_document,
                        amendments=[item.document() for item in self.amendments])
        return dict(member_ttl=self.member_ttl, router_ttl=self.router_ttl,
                    withdraw_wait=self.withdraw_wait, unknown=self.unknown,
                    pinned=[dict(vlan=vlan, port=port) for vlan, port in sorted(self.pinned)])

    def effective(self, vlan, tick):
        active = [item for item in self.amendments if item.covers(vlan, tick)]
        chosen = {}
        for item in sorted(active, key=lambda item: item.priority, reverse=True):
            for field in item.changes:
                chosen.setdefault(field, item)
        return EffectivePolicy(self, vlan, tick, chosen)


@dataclass(frozen=True)
class EffectivePolicy:
    policy: object
    vlan: int
    tick: int
    chosen: dict

    def _source(self, field):
        item = self.chosen.get(field)
        return item.id if item else BASE_SOURCE

    def _value(self, field, base_value):
        item = self.chosen.get(field)
        if item is None:
            return base_value
        return getattr(item, field)

    @property
    def member_ttl(self):
        return self._value('member_ttl', self.policy.member_ttl)

    @property
    def router_ttl(self):
        return self._value('router_ttl', self.policy.router_ttl)

    @property
    def withdraw_wait(self):
        return self._value('withdraw_wait', self.policy.withdraw_wait)

    @property
    def unknown(self):
        return self._value('unknown', self.policy.unknown)

    @property
    def pinned(self):
        item = self.chosen.get('pinned')
        if item is None:
            return self.policy.pinned
        return frozenset(item.pinned)

    def sources(self):
        return dict(member_ttl=self._source('member_ttl'), router_ttl=self._source('router_ttl'),
                    withdraw_wait=self._source('withdraw_wait'), unknown=self._source('unknown'),
                    pinned=self._source('pinned'), vlan=self.vlan, tick=self.tick,
                    windows=sorted({item.id for item in self.chosen.values()}))

    def document(self):
        return dict(vlan=self.vlan, tick=self.tick, member_ttl=self.member_ttl,
                    router_ttl=self.router_ttl, withdraw_wait=self.withdraw_wait,
                    unknown=self.unknown,
                    pinned=[dict(vlan=vlan, port=port) for vlan, port in sorted(self.pinned)],
                    sources=self.sources())


def _base_document(value, topology, label):
    row = record(value, label, POLICY_FIELDS)
    timers = [integer(row[key], name, 1, 10000) for key, name in (
        ('member_ttl', '成员老化'), ('router_ttl', '路由端口老化'), ('withdraw_wait', '离开等待'))]
    if row['unknown'] not in ('flood', 'routers'):
        raise InputError('未登记组策略必须是 VLAN 泛洪或仅路由器端口')
    pinned = _pinned(row['pinned'], topology)
    document = dict(member_ttl=timers[0], router_ttl=timers[1], withdraw_wait=timers[2],
                    unknown=row['unknown'],
                    pinned=[dict(vlan=vlan, port=port) for vlan, port in sorted(pinned)])
    return timers[0], timers[1], timers[2], row['unknown'], frozenset(pinned), document


def _pinned(value, topology):
    pinned = []
    for item in vector(value, '静态路由器端口', 384):
        ref = record(item, '静态路由器端口', ('vlan', 'port'))
        pair = integer(ref['vlan'], 'VLAN', 1, 4094), token(ref['port'], '端口')
        topology.require_lane_port(*pair)
        pinned.append(pair)
    return unique(pinned, '静态路由器端口')


def parse_amendment(value, topology, ticks):
    row = record(value, '策略窗口', ('id', 'vlan', 'start', 'end', 'priority'),
                 ('member_ttl', 'router_ttl', 'withdraw_wait', 'unknown', 'pinned'))
    vlan = integer(row['vlan'], '窗口 VLAN', 1, 4094)
    if vlan not in topology.lanes:
        raise InputError(f'策略窗口引用了未知 VLAN {vlan}')
    start = integer(row['start'], '窗口起点', 0, ticks - 1)
    end = integer(row['end'], '窗口终点', 1, ticks)
    if end <= start:
        raise InputError('策略窗口结束必须晚于开始')
    priority = integer(row['priority'], '窗口优先级', 0, 10000)
    changes = frozenset(key for key in ('member_ttl', 'router_ttl', 'withdraw_wait', 'unknown', 'pinned')
                        if key in row)
    if not changes:
        raise InputError('策略窗口必须至少调整一项候选设置')
    member_ttl = integer(row['member_ttl'], '成员老化', 1, 10000) if 'member_ttl' in row else None
    router_ttl = integer(row['router_ttl'], '路由端口老化', 1, 10000) if 'router_ttl' in row else None
    withdraw_wait = integer(row['withdraw_wait'], '离开等待', 1, 10000) if 'withdraw_wait' in row else None
    unknown = None
    if 'unknown' in row:
        unknown = row['unknown']
        if unknown not in ('flood', 'routers'):
            raise InputError('未登记组策略必须是 VLAN 泛洪或仅路由器端口')
    pinned = tuple(_pinned(row['pinned'], topology)) if 'pinned' in row else None
    if pinned is not None and any(pair[0] != vlan for pair in pinned):
        raise InputError('窗口静态路由器端口必须属于该窗口 VLAN')
    return Amendment(token(row['id'], '策略窗口编号'), vlan, start, end, priority, changes,
                     member_ttl, router_ttl, withdraw_wait, unknown, pinned)


def assert_no_conflicts(amendments):
    ordered = sorted(amendments, key=lambda item: item.id)
    for index, left in enumerate(ordered):
        for right in ordered[index + 1:]:
            if left.vlan != right.vlan:
                continue
            overlap = max(left.start, right.start) < min(left.end, right.end)
            if not overlap:
                continue
            shared = left.changes & right.changes
            if shared and left.priority == right.priority:
                fields = '、'.join(sorted(shared))
                raise InputError(
                    f'策略窗口 {left.id} 与 {right.id} 在 VLAN {left.vlan} 的重叠区间同改 {fields}，'
                    '且优先级相同，无法判定生效来源')
    return amendments


def parse_policy(value, topology, ticks=None):
    if not isinstance(value, dict):
        raise InputError('策略必须是对象')
    if 'base' in value or 'amendments' in value:
        row = record(value, '叠加策略', ('base', 'amendments'))
        base = parse_policy(row['base'], topology, ticks)
        if base.base_document is not None:
            raise InputError('叠加策略的基线不允许再嵌套窗口')
        ticks = _require_ticks(ticks)
        amendments = [parse_amendment(item, topology, ticks)
                      for item in vector(row['amendments'], '策略窗口', 64)]
        unique([item.id for item in amendments], '策略窗口编号')
        assert_no_conflicts(amendments)
        return Policy(base.member_ttl, base.router_ttl, base.withdraw_wait, base.unknown,
                      base.pinned, tuple(amendments), base.document())
    member_ttl, router_ttl, withdraw_wait, unknown, pinned, document = _base_document(value, topology, '策略')
    return Policy(member_ttl, router_ttl, withdraw_wait, unknown, pinned)


def _require_ticks(ticks):
    if ticks is None:
        raise InputError('策略窗口需要录制长度才能校验刻度')
    return ticks

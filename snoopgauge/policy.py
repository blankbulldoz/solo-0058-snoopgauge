from dataclasses import dataclass

from .fields import InputError, integer, record, token, unique, vector


@dataclass(frozen=True)
class Policy:
    member_ttl: int
    router_ttl: int
    withdraw_wait: int
    unknown: str
    pinned: frozenset
    query_leave: str = 'timer'

    def document(self):
        return dict(member_ttl=self.member_ttl, router_ttl=self.router_ttl, withdraw_wait=self.withdraw_wait,
                    unknown=self.unknown, pinned=[dict(vlan=vlan, port=port) for vlan, port in sorted(self.pinned)],
                    query_leave=self.query_leave)


def parse_policy(value, topology):
    row = record(value, '策略', ('member_ttl', 'router_ttl', 'withdraw_wait', 'unknown', 'pinned'),
                 ('query_leave',))
    timers = [integer(row[key], label, 1, 10000) for key, label in (
        ('member_ttl', '成员老化'), ('router_ttl', '路由端口老化'), ('withdraw_wait', '离开等待'))]
    if row['unknown'] not in ('flood', 'routers'):
        raise InputError('未登记组策略必须是 VLAN 泛洪或仅路由器端口')
    query_leave = row.get('query_leave', 'timer')
    if query_leave not in ('timer', 'response'):
        raise InputError('离开等待的查询模式必须是固定期限或查询响应期限')
    pinned = []
    for item in vector(row['pinned'], '静态路由器端口', 384):
        ref = record(item, '静态路由器端口', ('vlan', 'port'))
        pair = integer(ref['vlan'], 'VLAN', 1, 4094), token(ref['port'], '端口')
        topology.require_lane_port(*pair)
        pinned.append(pair)
    return Policy(*timers, row['unknown'], frozenset(unique(pinned, '静态路由器端口')), query_leave)

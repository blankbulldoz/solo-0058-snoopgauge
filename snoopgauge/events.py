from dataclasses import dataclass

from .addresses import group_address, source_address
from .fields import InputError, integer, record, token
from .subscriptions import MODES, parse_source_list

KINDS = {
    'up': ((), ()), 'down': ((), ()),
    'report': (('vlan', 'group'), ()), 'withdraw': (('vlan', 'group'), ('sources', 'listener')),
    'query': (('vlan',), ('group',)),
    'frame': (('vlan', 'group', 'source', 'octets'), ()),
    'listen': (('vlan', 'group', 'listener', 'mode', 'sources'), ()),
}


@dataclass(frozen=True)
class Event:
    id: str
    tick: int
    seq: int
    kind: str
    port: str
    data: dict

    @property
    def position(self):
        return self.tick, self.seq

    def document(self):
        return dict(id=self.id, tick=self.tick, seq=self.seq, kind=self.kind, port=self.port, **self.data)


def parse_event(row, topology, ticks):
    kind = row.get('kind') if isinstance(row, dict) else None
    if not isinstance(kind, str) or kind not in KINDS:
        raise InputError('录制含未知的事件类型')
    required, optional = KINDS[kind]
    record(row, '事件', ('id', 'tick', 'seq', 'kind', 'port') + required, optional)
    port = topology.require_port(token(row['port'], '事件端口'))
    data = {}
    if 'vlan' in row:
        data['vlan'] = integer(row['vlan'], 'VLAN', 1, 4094)
        topology.require_lane_port(data['vlan'], port)
    if 'group' in row:
        data['group'] = group_address(row['group'])
    if kind == 'frame':
        data['source'] = source_address(row['source'])
        data['octets'] = integer(row['octets'], '数据报字节数', 20, 65535)
    if kind == 'listen':
        data['listener'] = token(row['listener'], '听众编号')
        if row['mode'] not in MODES:
            raise InputError('听众模式必须是 include 或 exclude')
        data['mode'] = row['mode']
        data['sources'] = parse_source_list(row['sources'], '听众源清单')
    if kind == 'withdraw':
        if 'listener' in row:
            data['listener'] = token(row['listener'], '听众编号')
        if 'sources' in row:
            data['sources'] = parse_source_list(row['sources'], '离开源清单')
    return Event(token(row['id'], '事件编号'), integer(row['tick'], '刻度', 0, ticks - 1),
                 integer(row['seq'], '刻度内顺序', 0, 65535), kind, port, data)

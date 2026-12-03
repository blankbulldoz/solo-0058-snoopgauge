from dataclasses import dataclass

from .events import parse_event
from .fields import InputError, integer, record, unique, vector
from .topology import parse_topology


@dataclass(frozen=True)
class Recording:
    title: str
    ticks: int
    topology: object
    events: tuple
    frames: dict

    def document(self):
        return dict(title=self.title, ticks=self.ticks, **self.topology.document(),
                    events=[event.document() for event in self.events])


def parse_recording(value):
    row = record(value, '录制', ('title', 'ticks', 'ports', 'vlans', 'events'))
    title = row['title']
    if not isinstance(title, str) or not 1 <= len(title.strip()) <= 80 or any(ord(c) < 32 or 0xd800 <= ord(c) <= 0xdfff for c in title):
        raise InputError('录制标题必须含 1 至 80 个有效字符')
    ticks = integer(row['ticks'], '录制长度', 1, 10000)
    topology = parse_topology(row['ports'], row['vlans'])
    events = [parse_event(row, topology, ticks) for row in vector(row['events'], '事件', 1500, 1)]
    unique([event.id for event in events], '事件编号')
    unique([event.position for event in events], '刻度与顺序组合')
    validate_relays(events)
    events.sort(key=lambda event: event.position)
    return Recording(title.strip(), ticks, topology, tuple(events),
                     {event.id: event for event in events if event.kind == 'frame'})


def validate_relays(events):
    by_id = {event.id: event for event in events}
    sent = {event.id: event for event in events
            if event.kind == 'query' and 'group' in event.data and 'response' in event.data}
    for event in events:
        if event.kind != 'query' or 'relay' not in event.data:
            continue
        source = by_id.get(event.data['relay'])
        if source is None or source.id not in sent:
            raise InputError(f'查询 {event.id} 的转发引用必须指向带响应期限的组特定查询')
        if source.port == event.port:
            raise InputError(f'查询 {event.id} 不能在发出端口上作为接收副本')
        if (source.data['vlan'], source.data['group']) != (event.data['vlan'], event.data['group']):
            raise InputError(f'查询 {event.id} 的接收副本必须与原查询同 VLAN 同组')
        if source.position > event.position:
            raise InputError(f'查询 {event.id} 的接收时刻不能早于原查询发出时刻')

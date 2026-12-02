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
    events.sort(key=lambda event: event.position)
    return Recording(title.strip(), ticks, topology, tuple(events),
                     {event.id: event for event in events if event.kind == 'frame'})

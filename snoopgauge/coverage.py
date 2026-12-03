from dataclasses import dataclass

from .fields import InputError, integer, record, token, unique, vector


@dataclass(frozen=True)
class TapWindow:
    id: str
    vlan: int
    port: str
    start: int
    end: int

    @property
    def target(self):
        return self.vlan, self.port

    def includes(self, tick):
        return self.start <= tick < self.end

    def document(self):
        return dict(id=self.id, vlan=self.vlan, port=self.port, start=self.start, end=self.end)


class Coverage:
    def __init__(self, windows):
        self.windows = tuple(sorted(windows, key=lambda window: window.id))
        index = {}
        for win in self.windows:
            index.setdefault(win.target, []).append(win)
        self.by_target = index
        self.by_id = {win.id: win for win in self.windows}

    def covering(self, vlan, port, tick):
        return [win.id for win in self.by_target.get((vlan, port), ()) if win.includes(tick)]


def parse_coverage(items, recording):
    windows = []
    for value in vector(items, '镜像覆盖', 256):
        row = record(value, '镜像窗口', ('id', 'vlan', 'port', 'start', 'end'))
        vlan = integer(row['vlan'], 'VLAN', 1, 4094)
        port = token(row['port'], '端口')
        recording.topology.require_lane_port(vlan, port)
        start = integer(row['start'], '窗口起点', 0, recording.ticks - 1)
        end = integer(row['end'], '窗口终点', 1, recording.ticks)
        if end <= start:
            raise InputError('镜像窗口结束必须晚于开始')
        windows.append(TapWindow(token(row['id'], '镜像窗口编号'), vlan, port, start, end))
    unique([win.id for win in windows], '镜像窗口编号')
    return Coverage(windows)

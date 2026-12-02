from dataclasses import dataclass

from .coverage import parse_coverage
from .fields import InputError, record, token, unique, vector


@dataclass(frozen=True)
class Observation:
    coverage: object
    sightings: frozenset

    def document(self):
        return dict(windows=[win.document() for win in self.coverage.windows],
                    seen=[dict(frame=frame, port=port) for frame, port in sorted(self.sightings)])


def parse_observation(value, recording):
    row = record(value, '镜像证据', ('windows', 'seen'))
    coverage = parse_coverage(row['windows'], recording)
    seen = []
    for value in vector(row['seen'], '镜像目击', 10000):
        item = record(value, '镜像目击', ('frame', 'port'))
        frame_id = token(item['frame'], '数据报编号')
        port = recording.topology.require_port(token(item['port'], '镜像目击端口'))
        frame = recording.frames.get(frame_id)
        if not frame:
            raise InputError(f'镜像仅能引用已知数据报。{frame_id} 不存在')
        if not coverage.covering(frame.data['vlan'], port, frame.tick):
            raise InputError(f'{frame_id} 在 {port} 的目击超出镜像覆盖')
        seen.append((frame_id, port))
    return Observation(coverage, frozenset(unique(seen, '镜像目击')))

from dataclasses import dataclass

from .coverage import parse_coverage
from .fields import InputError, record, token, vector


@dataclass(frozen=True)
class Sighting:
    frame: str
    port: str
    window: str | None = None
    record: str | None = None

    @property
    def point(self):
        return self.window

    @property
    def key(self):
        return self.window, self.record

    def document(self):
        item = dict(frame=self.frame, port=self.port)
        if self.window is not None:
            item['window'] = self.window
        if self.record is not None:
            item['record'] = self.record
        return item


@dataclass(frozen=True)
class Association:
    frame: str
    port: str
    records: tuple

    def document(self):
        return dict(frame=self.frame, port=self.port,
                    records=[dict(window=window, record=record) for window, record in self.records])


def _sort_sighting(item):
    return item.frame, item.port, item.window is None, item.window or '', item.record is None, item.record or ''


def _sort_association(item):
    return item.frame, item.port, tuple((window is None, window or '', record is None, record or '')
                                        for window, record in item.records)


@dataclass(frozen=True)
class Observation:
    coverage: object
    sightings: frozenset
    records: frozenset
    associations: tuple

    def document(self):
        return dict(windows=[win.document() for win in self.coverage.windows],
                    seen=[item.document() for item in sorted(self.records, key=_sort_sighting)],
                    same=[item.document() for item in self.associations])

    def records_for(self, frame, port):
        return tuple(sorted((item for item in self.records if item.frame == frame and item.port == port),
                            key=_sort_sighting))

    def associations_for(self, frame, port):
        return tuple(item.records for item in self.associations if item.frame == frame and item.port == port)


def parse_observation(value, recording):
    row = record(value, '镜像证据', ('windows', 'seen'), ('same',))
    coverage = parse_coverage(row['windows'], recording)
    if row.get('same') is None and any('window' in item or 'record' in item for item in row['seen']):
        raise InputError('镜像目击含采集点时须同时给出副本关联列表，可为空')
    seen = []
    for value in vector(row['seen'], '镜像目击', 10000):
        item = record(value, '镜像目击', ('frame', 'port'), ('window', 'record'))
        frame_id = token(item['frame'], '数据报编号')
        port = recording.topology.require_port(token(item['port'], '镜像目击端口'))
        frame = recording.frames.get(frame_id)
        if not frame:
            raise InputError(f'镜像仅能引用已知数据报。{frame_id} 不存在')
        window = token(item['window'], '采集点编号') if 'window' in item else None
        note = token(item['record'], '原始记录编号') if 'record' in item else None
        if note is not None and window is None:
            raise InputError('原始记录编号必须附有采集点')
        covering = coverage.covering(frame.data['vlan'], port, frame.tick)
        if window is None:
            if not covering:
                raise InputError(f'{frame_id} 在 {port} 的目击超出镜像覆盖')
        else:
            win = coverage.by_id.get(window)
            if win is None:
                raise InputError(f'采集点 {window} 不存在')
            if win.vlan != frame.data['vlan'] or win.port != port:
                raise InputError(f'采集点 {window} 不观察 {frame_id} 在 {port} 的 VLAN {frame.data["vlan"]}')
            if not win.includes(frame.tick):
                raise InputError(f'{frame_id} 在 {port} 的目击超出采集点 {window} 的覆盖')
        seen.append(Sighting(frame_id, port, window, note))
    records = frozenset(seen)  # 同一采集点重读同一记录只保留一次
    associations = []
    for value in vector(row.get('same', []), '副本关联', 10000):
        item = record(value, '副本关联', ('frame', 'port', 'records'))
        frame_id = token(item['frame'], '数据报编号')
        port = recording.topology.require_port(token(item['port'], '副本关联端口'))
        refs = []
        for raw in vector(item['records'], '关联记录', 64, 2):
            ref = record(raw, '关联记录', ('window',), ('record',))
            window = token(ref['window'], '采集点编号')
            note = token(ref['record'], '原始记录编号') if 'record' in ref else None
            refs.append((window, note))
        if len(set(refs)) != len(refs):
            raise InputError(f'副本关联在 {frame_id} 引用了重复记录')
        windows = [window for window, _ in refs]
        if len(set(windows)) != len(windows):
            raise InputError(f'副本关联不能把同一采集点的不同记录认作同一份。{frame_id} 在 {port}')
        known = {(entry.window, entry.record) for entry in records if entry.frame == frame_id and entry.port == port}
        for ref in refs:
            if ref not in known:
                raise InputError(f'副本关联引用了不存在的记录。{frame_id} 在 {port}')
        associations.append(Association(frame_id, port, tuple(refs)))
    ordered = tuple(sorted(associations, key=_sort_association))
    for first, second in zip(ordered, ordered[1:]):
        if (first.frame, first.port, first.records) == (second.frame, second.port, second.records):
            raise InputError('副本关联存在重复项')
    _check_associations(ordered)
    return Observation(coverage, frozenset((item.frame, item.port) for item in records), records, ordered)


def _check_associations(associations):
    """A copy cannot be recorded twice by one collection point."""
    by_target = {}
    for item in associations:
        by_target.setdefault((item.frame, item.port), []).append(item.records)
    for (frame_id, port), groups in by_target.items():
        parent = {}

        def find(key):
            while parent[key] != key:
                parent[key] = parent[parent[key]]
                key = parent[key]
            return key

        for group in groups:
            for ref in group:
                parent.setdefault(ref, ref)
            for ref in group[1:]:
                if find(group[0]) != find(ref):
                    parent[find(ref)] = find(group[0])
        points = {}
        for key in parent:
            points.setdefault(find(key), []).append(key[0])
        for component in points.values():
            if len(set(component)) != len(component):
                raise InputError(f'副本关联使同一采集点重复记录同一份。{frame_id} 在 {port}')

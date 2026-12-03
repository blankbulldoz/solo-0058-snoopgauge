def _components(observation, frame_id, port):
    """Group raw records that are one and the same copy.

    Records kept by one collection point are always separate copies; only an
    explicit association can join records seen at different points.
    """
    records = observation.records_for(frame_id, port)
    if not records:
        return []
    parent = {record.key: record.key for record in records}

    def find(key):
        while parent[key] != key:
            parent[key] = parent[parent[key]]
            key = parent[key]
        return key

    for group in observation.associations_for(frame_id, port):
        for ref in group[1:]:
            if find(group[0]) != find(ref):
                parent[find(ref)] = find(group[0])

    points = {}
    for record in records:
        points.setdefault(find(record.key), set()).add(record.window)
    return [frozenset(value) for value in points.values()]


def _chromatic(sets):
    """Exact minimum copy count: components sharing a point cannot be one copy."""
    count = len(sets)
    if count <= 1:
        return count
    neighbours = [set() for _ in range(count)]
    for a in range(count):
        for b in range(a + 1, count):
            if sets[a] & sets[b]:
                neighbours[a].add(b)
                neighbours[b].add(a)
    lower = max(sum(1 for members in sets if point in members) for point in set().union(*sets))

    def feasible(limit):
        colours = [-1] * count
        forbidden = [set() for _ in range(count)]

        def search(used):
            if used == count:
                return True
            best, score = -1, None
            for node in range(count):
                if colours[node] < 0:
                    candidate = (len(forbidden[node]), len(neighbours[node]), -node)
                    if score is None or candidate > score:
                        best, score = node, candidate
            top = min(limit - 1, max(colours[node] for node in range(count)) + 1)
            for colour in range(top + 1):
                if colour in forbidden[best]:
                    continue
                colours[best] = colour
                touched = []
                for other in neighbours[best]:
                    if colours[other] < 0 and colour not in forbidden[other]:
                        forbidden[other].add(colour)
                        touched.append(other)
                if search(used + 1):
                    return True
                for other in touched:
                    forbidden[other].remove(colour)
                colours[best] = -1
            return False

        return search(0)

    for limit in range(max(lower, 1), count + 1):
        if feasible(limit):
            return limit
    return count


def _relation(low, high, predicted):
    if low > predicted:
        return 'over'
    if low == high == 0:
        return 'zero'
    if high < predicted:
        return 'under'
    if low == high == predicted:
        return 'match'
    return 'maybe'


def copy_bounds(observation, frame_id, port, predicted):
    """Smallest and largest copy counts the retained records can explain.

    The minimum merges every component that no collection point tells apart;
    the maximum keeps each component as its own copy. The same raw records
    explain both endpoints.
    """
    records = observation.records_for(frame_id, port)
    if not records:
        return dict(min=0, max=0, predicted=predicted, relation=_relation(0, 0, predicted))
    sets = _components(observation, frame_id, port)
    minimum = _chromatic(sets)
    maximum = len(sets)
    return dict(min=minimum, max=maximum, predicted=predicted,
                relation=_relation(minimum, maximum, predicted))


def grade(frame, port, observation):
    windows = observation.coverage.covering(frame['vlan'], port['port'], frame['tick'])
    records = observation.records_for(frame['id'], port['port'])
    if not windows:
        copies = dict(min=None, max=None, predicted=int(port['forward']), relation='uncovered')
        return dict(status='uncovered', windows=[], seen=None, records=[], same=[], copies=copies)
    copies = copy_bounds(observation, frame['id'], port['port'], int(port['forward']))
    seen = bool(records)
    if not seen:
        status = 'missing' if port['forward'] else 'confirmed-absent'
    elif not port['forward']:
        status = 'unexpected'
    elif copies['min'] > copies['predicted']:
        status = 'duplicated'
    elif copies['max'] > copies['predicted']:
        status = 'ambiguous'
    else:
        status = 'confirmed'
    same = [dict(records=[dict(window=window, record=record) for window, record in group])
            for group in observation.associations_for(frame['id'], port['port'])]
    return dict(status=status, windows=windows, seen=seen,
                records=[sighting.document() for sighting in records],
                same=same, copies=copies)


def _summary(frame):
    rows = [row for row in frame['ports'] if row['reason'] not in ('other-vlan', 'ingress')]
    covered = [row['port'] for row in rows if row['evidence']['windows']]
    uncovered = [row['port'] for row in rows if not row['evidence']['windows']]
    low = sum(row['evidence']['copies']['min'] for row in rows if row['evidence']['windows'])
    high = sum(row['evidence']['copies']['max'] for row in rows if row['evidence']['windows'])
    predicted_covered = sum(1 for row in rows if row['evidence']['windows'] and row['forward'])
    predicted = len(frame['egress'])
    if not covered:
        relation = 'uncovered'
    elif low > predicted_covered:
        relation = 'over'
    elif uncovered:
        relation = 'maybe'
    else:
        relation = _relation(low, high, predicted)
    return dict(min=low, max=high, predicted=predicted, relation=relation,
                covered=sorted(covered), uncovered=sorted(uncovered))


def attach_evidence(frames, observation):
    for frame in frames.values():
        for port in frame['ports']:
            port['evidence'] = grade(frame, port, observation)
        frame['copies'] = _summary(frame)

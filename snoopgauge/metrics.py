from collections import Counter, defaultdict


def tally(frames):
    counts = Counter()
    copies = Counter()
    bounds = [0, 0]
    relations = Counter()
    copies_by_port = defaultdict(lambda: [0, 0])
    for frame in frames.values():
        summary = frame.get('copies')
        if summary:
            relations[summary['relation']] += 1
            if summary['relation'] != 'uncovered':
                bounds[0] += summary['min']
                bounds[1] += summary['max']
        for port in frame['ports']:
            status = port['evidence']['status']
            counts[status] += 1
            if port['evidence']['windows']:
                copies[port['evidence']['copies']['relation']] += 1
            if port['forward']:
                usage = copies_by_port[frame['vlan'], port['port']]
                usage[0] += 1
                usage[1] += frame['octets']
    return dict(frames=len(frames), evidence=dict(sorted(counts.items())),
                copies=dict(sorted(copies.items())),
                observed=dict(min=bounds[0], max=bounds[1]),
                relation=dict(sorted(relations.items())),
                usage=[dict(vlan=vlan, port=port, copies=usage[0], octets=usage[1])
                       for (vlan, port), usage in sorted(copies_by_port.items())])

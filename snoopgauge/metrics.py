from collections import Counter, defaultdict


def tally(frames):
    counts = Counter()
    copies = defaultdict(lambda: [0, 0])
    for frame in frames.values():
        for port in frame['ports']:
            counts[port['evidence']['status']] += 1
            if port['forward']:
                usage = copies[frame['vlan'], port['port']]
                usage[0] += 1
                usage[1] += frame['octets']
    return dict(frames=len(frames), evidence=dict(sorted(counts.items())),
                usage=[dict(vlan=vlan, port=port, copies=usage[0], octets=usage[1])
                       for (vlan, port), usage in sorted(copies.items())])

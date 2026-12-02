def grade(frame, port, observation):
    windows = observation.coverage.covering(frame['vlan'], port['port'], frame['tick'])
    if not windows:
        return dict(status='uncovered', windows=[], seen=None)
    seen = (frame['id'], port['port']) in observation.sightings
    if seen and not port['forward']:
        status = 'unexpected'
    elif port['forward'] and not seen:
        status = 'missing'
    else:
        status = 'confirmed' if seen else 'confirmed-absent'
    return dict(status=status, windows=windows, seen=seen)


def attach_evidence(frames, observation):
    for frame in frames.values():
        for port in frame['ports']:
            port['evidence'] = grade(frame, port, observation)

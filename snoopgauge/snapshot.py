def closing_state(replay):
    tick = replay.recording.ticks - 1
    retirements = replay.expire(tick)
    routers = []
    for vlan, ports in sorted(replay.recording.topology.lanes.items()):
        effective = replay.policy.effective(vlan, tick)
        for port in sorted(ports):
            entry = replay.routers.for_port(vlan, port, effective, replay.links[port].up)
            if entry:
                routers.append(dict(vlan=vlan, port=port, **entry))
    return dict(tick=tick, retired=retirements,
                links=[dict(port=port, **link.document()) for port, link in sorted(replay.links.items())],
                listeners=[dict(vlan=vlan, group=group, port=port, **entry.document())
                           for (vlan, group, port), entry in sorted(replay.members.entries.items())],
                routers=routers)

def closing_state(replay):
    tick = replay.recording.ticks - 1
    retirements = replay.expire(tick)
    return dict(tick=tick, retired=retirements,
                links=[dict(port=port, **link.document()) for port, link in sorted(replay.links.items())],
                listeners=[dict(vlan=vlan, group=group, port=port, **entry.document())
                           for (vlan, group, port), entry in sorted(replay.members.entries.items())],
                subscriptions=[dict(vlan=vlan, group=group, port=port, **entry.document())
                               for (vlan, group, port, listener), entry
                               in sorted(replay.subscriptions.entries.items())],
                routers=[dict(vlan=vlan, port=port, **entry)
                         for vlan, ports in sorted(replay.recording.topology.lanes.items())
                         for port in sorted(ports)
                         if (entry := replay.routers.for_port(vlan, port, replay.policy, replay.links[port].up))])

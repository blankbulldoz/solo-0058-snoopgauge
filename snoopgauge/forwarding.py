from .addresses import is_link_local


def decide(frame, topology, links, members, routers, policy):
    vlan, group = frame.data['vlan'], frame.data['group']
    effective = policy.effective(vlan, frame.tick)
    eligible = topology.lanes[vlan]
    listeners = members.for_group(vlan, group)
    ingress_up = links[frame.port].up
    if not ingress_up:
        mode = 'ingress-down'
    elif is_link_local(group):
        mode = 'link-local'
    elif listeners:
        mode = 'registered'
    else:
        mode = 'unknown-flood' if effective.unknown == 'flood' else 'unknown-routers'
    rows = []
    for port, link in sorted(links.items()):
        listener = listeners.get(port)
        router = routers.for_port(vlan, port, effective, link.up) if port in eligible else None
        if port == frame.port:
            reason, forward = 'ingress', False
        elif port not in eligible:
            reason, forward = 'other-vlan', False
        elif not link.up:
            reason, forward = 'port-down', False
        elif not ingress_up:
            reason, forward = 'ingress-down', False
        elif mode in ('link-local', 'unknown-flood'):
            reason, forward = mode, True
        elif listener:
            reason, forward = 'listener', True
        elif router:
            reason, forward = 'router', True
        else:
            reason, forward = 'pruned', False
        rows.append(dict(port=port, forward=forward, reason=reason, link=link.document(),
                         member=listener.document() if listener else None, router=router))
    return dict(**frame.document(), mode=mode, effective=effective.document(), ports=rows,
                egress=[row['port'] for row in rows if row['forward']])

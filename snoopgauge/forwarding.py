from .addresses import is_link_local
from .subscriptions import accepts_source


def decide(frame, topology, links, members, subscriptions, routers, policy):
    vlan, group, source = frame.data['vlan'], frame.data['group'], frame.data['source']
    eligible = topology.lanes[vlan]
    listeners = members.for_group(vlan, group)
    source_listeners = subscriptions.group_listeners(vlan, group)
    ingress_up = links[frame.port].up
    if not ingress_up:
        mode = 'ingress-down'
    elif is_link_local(group):
        mode = 'link-local'
    elif listeners or source_listeners:
        mode = 'registered'
    else:
        mode = 'unknown-flood' if policy.unknown == 'flood' else 'unknown-routers'
    rows = []
    for port, link in sorted(links.items()):
        legacy = listeners.get(port)
        contributions = source_listeners.get(port)
        router = routers.for_port(vlan, port, policy, link.up) if port in eligible else None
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
        elif legacy:
            reason, forward = 'listener', True
        elif contributions and accepts_source(contributions, source):
            reason, forward = 'source-listener', True
        elif contributions:
            reason, forward = 'source-pruned', False
        elif router:
            reason, forward = 'router', True
        else:
            reason, forward = 'pruned', False
        rows.append(dict(port=port, forward=forward, reason=reason, link=link.document(),
                         member=legacy.document() if legacy else None,
                         subscriptions=[entry.document() for entry in (contributions or [])],
                         router=router))
    return dict(**frame.document(), mode=mode, ports=rows,
                egress=[row['port'] for row in rows if row['forward']])

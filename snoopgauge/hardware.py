from .addresses import is_link_local, multicast_mac


def hardware_entry(members, vlan, mac):
    """汇集同一 VLAN 内折叠到该组播 MAC 的、仍登记监听表项。

    硬件表只认识 (VLAN, 组播目的 MAC)；同 MAC 的多个 IP 组（别名组）
    的监听端口合并为一份出口集合，同一端口只保留一份。
    """
    contributors = {}
    groups = set()
    for group, port, entry in members.lane_entries(vlan):
        if multicast_mac(group) != mac:
            continue
        groups.add(group)
        contributors.setdefault(port, []).append((group, entry))
    return groups, contributors


def decide_mac(frame, topology, links, members, routers, policy):
    vlan, group = frame.data['vlan'], frame.data['group']
    mac = multicast_mac(group)
    eligible = topology.lanes[vlan]
    ingress_up = links[frame.port].up
    own_listeners = members.for_group(vlan, group)
    if not ingress_up:
        mode = 'ingress-down'
        groups, contributors = set(), {}
    elif is_link_local(group):
        mode = 'link-local'
        groups, contributors = set(), {}
    else:
        groups, contributors = hardware_entry(members, vlan, mac)
        if contributors:
            mode = 'hardware-registered'
        else:
            mode = 'unknown-flood' if policy.unknown == 'flood' else 'unknown-routers'
    hardware = []
    for port, sources in sorted(contributors.items()):
        lineage = [dict(group=addr, **entry.document()) for addr, entry in sorted(sources)]
        hardware.append(dict(port=port, groups=sorted(addr for addr, _ in sources), sources=lineage))
    rows = []
    for port, link in sorted(links.items()):
        listener = own_listeners.get(port)
        router = routers.for_port(vlan, port, policy, link.up) if port in eligible else None
        if port == frame.port:
            reason, forward = 'ingress', False
        elif port not in eligible:
            reason, forward = 'other-vlan', False
        elif not link.up:
            reason, forward = 'port-down', False
        elif not ingress_up:
            reason, forward = 'ingress-down', False
        elif mode == 'link-local':
            reason, forward = 'link-local', True
        elif mode == 'unknown-flood':
            reason, forward = 'unknown-flood', True
        elif port in contributors:
            reason, forward = 'mac-listener', True
        elif router:
            reason, forward = 'router', True
        else:
            reason, forward = 'pruned', False
        rows.append(dict(port=port, forward=forward, reason=reason, link=link.document(),
                         member=listener.document() if listener else None, router=router,
                         mac_sources=next((item['sources'] for item in hardware if item['port'] == port), [])))
    return dict(**frame.document(), mode=mode, match='mac', mac=mac,
                hardware=dict(mac=mac, groups=sorted(groups), contributors=hardware),
                ports=rows, egress=[row['port'] for row in rows if row['forward']])

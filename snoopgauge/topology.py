from dataclasses import dataclass

from .fields import InputError, integer, record, token, unique, vector


@dataclass(frozen=True)
class Topology:
    initial_links: dict
    lanes: dict

    def require_port(self, port):
        if port not in self.initial_links:
            raise InputError(f'未知端口 {port}')
        return port

    def require_lane_port(self, vlan, port):
        self.require_port(port)
        if vlan not in self.lanes or port not in self.lanes[vlan]:
            raise InputError(f'端口 {port} 不属于 VLAN {vlan}')

    def document(self):
        return {
            'ports': [{'id': port, 'up': up} for port, up in sorted(self.initial_links.items())],
            'vlans': [{'id': vlan, 'ports': sorted(ports)} for vlan, ports in sorted(self.lanes.items())],
        }


def parse_topology(ports, vlans):
    links = {}
    for row in vector(ports, '端口', 24, 2):
        row = record(row, '端口', ('id', 'up'))
        port = token(row['id'], '端口编号')
        if type(row['up']) is not bool or port in links:
            raise InputError(f'端口 {port} 重复或链路初态无效')
        links[port] = row['up']
    lanes = {}
    for row in vector(vlans, 'VLAN', 16, 1):
        row = record(row, 'VLAN', ('id', 'ports'))
        vlan = integer(row['id'], 'VLAN 编号', 1, 4094)
        members = unique([token(p, 'VLAN 端口') for p in vector(row['ports'], 'VLAN 端口', 24, 2)], 'VLAN 端口')
        if vlan in lanes or any(p not in links for p in members):
            raise InputError(f'VLAN {vlan} 重复或引用未知端口')
        lanes[vlan] = frozenset(members)
    return Topology(links, lanes)

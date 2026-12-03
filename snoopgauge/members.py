from dataclasses import dataclass


@dataclass(frozen=True)
class Membership:
    deadline: int
    report: str
    withdrawal: str | None = None
    wait_seq: int | None = None
    query: str | None = None

    def document(self):
        return dict(deadline=self.deadline, report=self.report, withdrawal=self.withdrawal,
                    query=self.query, state='waiting' if self.withdrawal is not None else 'listening')


class MemberTable:
    def __init__(self):
        self.entries = {}
        self.waits = {}
        self.offers = {}

    def expire(self, tick):
        return self._remove(lambda key, value: value.deadline <= tick)

    def flush(self, port):
        return self._remove(lambda key, value: key[2] == port)

    def _remove(self, predicate):
        dropped = [key for key, value in self.entries.items() if predicate(key, value)]
        for key in sorted(dropped):
            value = self.entries.pop(key)
            yield dict(vlan=key[0], group=key[1], port=key[2], **value.document())

    def apply(self, event, policy):
        key = event.data['vlan'], event.data['group'], event.port
        previous = self.entries.get(key)
        if event.kind == 'report':
            self.entries[key] = Membership(event.tick + policy.member_ttl, event.id)
            return 'renewed' if previous else 'learned'
        if previous is None:
            return 'absent'
        deadline = min(previous.deadline, event.tick + policy.withdraw_wait)
        if previous.withdrawal is not None and deadline == previous.deadline:
            return 'already-waiting'
        wait_seq = self.waits.get(key, 0) + 1
        self.waits[key] = wait_seq
        self.entries[key] = Membership(deadline, previous.report, event.id, wait_seq)
        return 'waiting'

    def offer_query(self, event, generation):
        """组特定查询发出时，登记同 VLAN 同组各端口当时的离开等待。"""
        vlan, group = event.data['vlan'], event.data['group']
        ports = {}
        for (vid, addr, port), entry in self.entries.items():
            if vid == vlan and addr == group and entry.withdrawal is not None:
                ports[port] = (entry.wait_seq, generation)
        self.offers[event.id] = dict(vlan=vlan, group=group, response=event.data['response'],
                                     ports=ports)

    def accept_query(self, event, generation):
        """监听口收到组特定查询副本，按发出时的同一次等待缩短离开期限。"""
        offer = self.offers.get(event.data.get('relay'))
        key = event.data['vlan'], event.data['group'], event.port
        current = self.entries.get(key)
        if offer is None or current is None or current.withdrawal is None:
            return 'absent'
        if (event.data['vlan'], event.data['group']) != (offer['vlan'], offer['group']):
            return 'absent'
        marker = offer['ports'].get(event.port)
        if marker is None or current.wait_seq != marker[0] or generation != marker[1]:
            return 'already-waiting'
        if current.query == event.data['relay']:
            return 'already-waiting'
        deadline = min(current.deadline, event.tick + offer['response'])
        if deadline == current.deadline:
            return 'already-waiting'
        self.entries[key] = Membership(deadline, current.report, current.withdrawal,
                                       current.wait_seq, event.data['relay'])
        return 'waiting-shortened'

    def for_group(self, vlan, group):
        return {p: entry for (vid, addr, p), entry in self.entries.items() if (vid, addr) == (vlan, group)}

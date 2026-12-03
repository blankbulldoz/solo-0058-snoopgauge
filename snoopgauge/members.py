from dataclasses import dataclass


@dataclass(frozen=True)
class Membership:
    deadline: int
    report: str
    withdrawal: str | None = None

    def document(self):
        return dict(deadline=self.deadline, report=self.report, withdrawal=self.withdrawal,
                    state='waiting' if self.withdrawal is not None else 'listening')


class MemberTable:
    def __init__(self):
        self.entries = {}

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
        self.entries[key] = Membership(deadline, previous.report, event.id)
        return 'waiting'

    def for_group(self, vlan, group):
        return {p: entry for (vid, addr, p), entry in self.entries.items() if (vid, addr) == (vlan, group)}

    def lane_entries(self, vlan):
        """同一 VLAN 内仍登记的监听表项，供按组播目的 MAC 折叠硬件出口。"""
        return [(addr, port, entry) for (vid, addr, port), entry in self.entries.items() if vid == vlan]

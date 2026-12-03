from dataclasses import dataclass


@dataclass(frozen=True)
class Discovery:
    deadline: int
    query: str
    group: str | None
    ttl_source: str = 'base'

    def document(self):
        return dict(deadline=self.deadline, query=self.query, group=self.group,
                    ttl_source=self.ttl_source)


class RouterTable:
    def __init__(self):
        self.entries = {}

    def learn(self, event, policy):
        self.entries[event.data['vlan'], event.port] = Discovery(
            event.tick + policy.router_ttl, event.id, event.data.get('group'),
            policy.sources()['router_ttl'])

    def expire(self, tick):
        return self._remove(lambda key, entry: entry.deadline <= tick)

    def flush(self, port):
        return self._remove(lambda key, entry: key[1] == port)

    def _remove(self, predicate):
        for vlan, port in sorted(key for key, entry in self.entries.items() if predicate(key, entry)):
            entry = self.entries.pop((vlan, port))
            yield dict(vlan=vlan, port=port, **entry.document())

    def for_port(self, vlan, port, policy, is_up):
        detected = self.entries.get((vlan, port))
        if not is_up:
            return None
        static = (vlan, port) in policy.pinned
        if not static and detected is None:
            return None
        return dict(static=static, static_source=policy.sources()['pinned'] if static else None,
                    discovered=detected.document() if detected else None)

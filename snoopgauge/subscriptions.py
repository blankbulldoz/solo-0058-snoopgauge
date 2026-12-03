from dataclasses import dataclass

from .addresses import source_address
from .fields import unique, vector

MODES = ('include', 'exclude')


@dataclass(frozen=True)
class Subscription:
    listener: str
    mode: str
    sources: frozenset
    deadline: int
    report: str
    withdrawal: str | None = None

    def document(self):
        return dict(listener=self.listener, mode=self.mode, sources=sorted(self.sources),
                    deadline=self.deadline, report=self.report, withdrawal=self.withdrawal,
                    state='waiting' if self.withdrawal is not None else 'listening')


class SubscriptionTable:
    """逐听众的按源贡献，键为 (VLAN, 组, 端口, 听众)。"""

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
        key = event.data['vlan'], event.data['group'], event.port, event.data['listener']
        previous = self.entries.get(key)
        if event.kind == 'listen':
            self.entries[key] = Subscription(
                event.data['listener'], event.data['mode'], frozenset(event.data['sources']),
                event.tick + policy.member_ttl, event.id)
            return 'renewed' if previous else 'learned'
        if previous is None:
            return 'absent'
        sources = event.data.get('sources')
        if sources is not None and set(sources) < set(previous.sources):
            remaining = frozenset(set(previous.sources) - set(sources))
        else:
            remaining = previous.sources
        deadline = min(previous.deadline, event.tick + policy.withdraw_wait)
        if previous.withdrawal is not None and deadline == previous.deadline:
            return 'already-waiting'
        self.entries[key] = Subscription(previous.listener, previous.mode, remaining,
                                         deadline, previous.report, event.id)
        return 'waiting'

    def group_listeners(self, vlan, group):
        return {port: [entry for (vid, addr, p, _), entry in self.entries.items()
                       if (vid, addr, p) == (vlan, group, port)]
                for (vid, addr, port) in {key[:3] for key in self.entries
                                           if (key[0], key[1]) == (vlan, group)}}


def accepts_source(entries, source):
    """合并同一端口上各听众的贡献，判断该源是否放行。

    每份贡献独立表达一台机器的意图：include 只接纳清单内源，exclude 接纳清单外源；
    端口在任一听众接纳时即收到一份，单个听众的排除不否决其他听众的明确订阅。
    """
    return any(source in entry.sources if entry.mode == 'include'
               else source not in entry.sources for entry in entries)


def parse_source_list(row, label, limit=32):
    sources = []
    for value in vector(row, label, limit, 1):
        sources.append(source_address(value))
    return unique(sources, label + '中的数据源')

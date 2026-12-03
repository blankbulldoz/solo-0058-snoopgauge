from .forwarding import decide
from .journal import make_step, retirement
from .links import Link
from .members import MemberTable
from .routers import RouterTable
from .subscriptions import SubscriptionTable


class Replay:
    def __init__(self, recording, policy):
        self.recording = recording
        self.policy = policy
        self.links = {port: Link(up) for port, up in recording.topology.initial_links.items()}
        self.members = MemberTable()
        self.subscriptions = SubscriptionTable()
        self.routers = RouterTable()
        self.frames = {}
        self.journal = []

    def run(self):
        previous_tick = -1
        for event in self.recording.events:
            retired = []
            if event.tick != previous_tick:
                retired.extend(self.expire(event.tick))
                previous_tick = event.tick
            effect = self.apply(event, retired)
            self.journal.append(make_step(event, effect, retired))
        return self

    def expire(self, tick):
        return sorted(retirement(self.members.expire(tick), self.subscriptions.expire(tick),
                                 self.routers.expire(tick), 'timeout'),
                      key=lambda row: (row['deadline'], row['table'], row['vlan'], row['port'],
                                       row.get('group', ''), row.get('listener', '')))

    def apply(self, event, retired):
        link = self.links[event.port]
        if event.kind in ('up', 'down'):
            if not link.apply(event):
                return 'unchanged'
            if event.kind == 'down':
                retired.extend(retirement(self.members.flush(event.port),
                                          self.subscriptions.flush(event.port),
                                          self.routers.flush(event.port),
                                          'link-down', at=event.tick, trigger=event.id))
            return event.kind
        if event.kind == 'frame':
            result = decide(event, self.recording.topology, self.links, self.members,
                            self.subscriptions, self.routers, self.policy)
            self.frames[event.id] = result
            return result['mode']
        if not link.up:
            return 'ignored-down'
        if event.kind == 'query':
            self.routers.learn(event, self.policy)
            return 'router-learned'
        if event.kind == 'listen':
            return self.subscriptions.apply(event, self.policy)
        if event.kind == 'withdraw' and 'listener' in event.data:
            return self.subscriptions.apply(event, self.policy)
        return self.members.apply(event, self.policy)

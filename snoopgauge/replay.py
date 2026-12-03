from .forwarding import decide
from .hardware import decide_mac
from .journal import make_step, retirement
from .links import Link
from .members import MemberTable
from .routers import RouterTable


class Replay:
    def __init__(self, recording, policy, match='group'):
        self.recording = recording
        self.policy = policy
        self.match = match
        self.links = {port: Link(up) for port, up in recording.topology.initial_links.items()}
        self.members = MemberTable()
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
        return sorted(retirement(self.members.expire(tick), self.routers.expire(tick), 'timeout'),
                      key=lambda row: (row['deadline'], row['table'], row['vlan'], row['port'], row.get('group', '')))

    def apply(self, event, retired):
        link = self.links[event.port]
        if event.kind in ('up', 'down'):
            if not link.apply(event):
                return 'unchanged'
            if event.kind == 'down':
                retired.extend(retirement(self.members.flush(event.port), self.routers.flush(event.port),
                                          'link-down', at=event.tick, trigger=event.id))
            return event.kind
        if event.kind == 'frame':
            adjudicate = decide_mac if self.match == 'mac' else decide
            result = adjudicate(event, self.recording.topology, self.links, self.members, self.routers, self.policy)
            self.frames[event.id] = result
            return result['mode']
        if not link.up:
            return 'ignored-down'
        if event.kind == 'query':
            self.routers.learn(event, self.policy)
            return 'router-learned'
        return self.members.apply(event, self.policy)

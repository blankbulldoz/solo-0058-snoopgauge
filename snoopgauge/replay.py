from .forwarding import decide
from .journal import make_step, retirement
from .links import Link
from .members import MemberTable
from .routers import RouterTable


class Replay:
    def __init__(self, recording, policy):
        self.recording = recording
        self.policy = policy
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
            effect, basis = self.apply(event, retired)
            self.journal.append(make_step(event, effect, retired, basis))
        return self

    def expire(self, tick):
        return sorted(retirement(self.members.expire(tick), self.routers.expire(tick), 'timeout'),
                      key=lambda row: (row['deadline'], row['table'], row['vlan'], row['port'], row.get('group', '')))

    def apply(self, event, retired):
        link = self.links[event.port]
        if event.kind in ('up', 'down'):
            if not link.apply(event):
                return 'unchanged', None
            if event.kind == 'down':
                retired.extend(retirement(self.members.flush(event.port), self.routers.flush(event.port),
                                          'link-down', at=event.tick, trigger=event.id))
            return event.kind, None
        if event.kind == 'frame':
            result = decide(event, self.recording.topology, self.links, self.members, self.routers, self.policy)
            self.frames[event.id] = result
            return result['mode'], result['effective']['sources']
        if not link.up:
            return 'ignored-down', None
        effective = self.policy.effective(event.data['vlan'], event.tick)
        if event.kind == 'query':
            self.routers.learn(event, effective)
            return 'router-learned', effective.sources()
        return self.members.apply(event, effective), effective.sources()

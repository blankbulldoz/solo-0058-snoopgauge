from dataclasses import dataclass

from .delta import policy_delta
from .fields import record
from .metrics import tally
from .policy import parse_policy
from .recording import parse_recording
from .replay import Replay
from .sightings import parse_observation
from .snapshot import closing_state
from .verdict import attach_evidence


@dataclass(frozen=True)
class Workbench:
    recording: object
    left: object
    right: object
    observation: object

    def document(self):
        return dict(recording=self.recording.document(), left=self.left.document(), right=self.right.document(),
                    observation=self.observation.document())

    def study(self):
        left = self.run(self.left)
        right = self.run(self.right)
        changes = policy_delta(left['frames'], right['frames'])
        return dict(title=self.recording.title, left=left, right=right, changes=changes,
                    policy_windows=dict(left=[item.document() for item in self.left.amendments],
                                        right=[item.document() for item in self.right.amendments]))

    def run(self, policy):
        replay = Replay(self.recording, policy).run()
        attach_evidence(replay.frames, self.observation)
        return dict(frames=replay.frames, journal=replay.journal, closing=closing_state(replay),
                    totals=tally(replay.frames))


def load_workbench(value):
    row = record(value, '工作记录', ('recording', 'left', 'right', 'observation'))
    recording = parse_recording(row['recording'])
    return Workbench(recording, parse_policy(row['left'], recording.topology, recording.ticks),
                     parse_policy(row['right'], recording.topology, recording.ticks),
                     parse_observation(row['observation'], recording))

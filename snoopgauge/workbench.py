from dataclasses import dataclass

from .delta import policy_delta
from .fields import record
from .hardware_delta import folding_report, hardware_delta, lane_gross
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
                    hardware=dict(left=self.hardware_view(self.left, left),
                                  right=self.hardware_view(self.right, right)))

    def hardware_view(self, policy, run):
        """同策略冷启动的按 MAC 建表回放，与按 IP 组的结果并排。"""
        hardware = Replay(self.recording, policy, match='mac').run()
        attach_evidence(hardware.frames, self.observation)
        return dict(frames=hardware.frames,
                    changes=hardware_delta(run['frames'], hardware.frames),
                    lane_gross=lane_gross(run['frames'], hardware.frames),
                    folding=folding_report(run['frames'], hardware.frames))

    def run(self, policy):
        replay = Replay(self.recording, policy).run()
        attach_evidence(replay.frames, self.observation)
        return dict(frames=replay.frames, journal=replay.journal, closing=closing_state(replay),
                    totals=tally(replay.frames))


def load_workbench(value):
    row = record(value, '工作记录', ('recording', 'left', 'right', 'observation'))
    recording = parse_recording(row['recording'])
    return Workbench(recording, parse_policy(row['left'], recording.topology),
                     parse_policy(row['right'], recording.topology), parse_observation(row['observation'], recording))

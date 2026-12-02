from dataclasses import dataclass


@dataclass
class Link:
    up: bool
    generation: int = 0
    event: str | None = None

    def apply(self, event):
        up = event.kind == 'up'
        if self.up == up:
            return False
        self.up = up
        self.event = event.id
        self.generation += 1
        return True

    def document(self):
        return dict(up=self.up, generation=self.generation, event=self.event)

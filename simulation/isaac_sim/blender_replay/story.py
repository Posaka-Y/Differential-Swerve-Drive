"""Edit list. Playback rates refer to the source simulation clock, in seconds."""

from dataclasses import dataclass

FPS = 30
# Fixed orthographic camera shared with the projected pusher outline.
PUSH_VIEW = ((0.77, 3.46, 0.11), 0.0, 73, 4.24, 0.0)


@dataclass(frozen=True)
class Shot:
    source: str
    first: float
    speed: float
    frames: int
    lens: str

    def time(self, frame):
        return self.first + self.speed * (frame - 1) / FPS


SHOTS = {
    "cover": Shot("tuned", 0, 0, 108, "portrait"),
    "module": Shot("tuned", 0.03, 0.50, 120, "module"),
    "parallel": Shot("parallel", 0, 2, 258, "parallel"),
    "baseline": Shot("reference", 0, 1, 165, "course"),
    "cross": Shot("tuned", 0, 1, 375, "course"),
    "offset": Shot("offset", 6.05, 1, 195, "track"),
    "clear": Shot("opening", 0, 2.5, 135, "clear"),
    "approach": Shot("opening", 13.25, 2.5, 105, "sweep"),
    "pickup": Shot("opening", 22, 2, 150, "pickup"),
    "lift": Shot("opening", 32, 2, 75, "lift"),
    "drop": Shot("opening", 37, 0.75, 112, "basket"),
    "second": Shot("opening", 41, 4, 138, "overview"),
    "red09": Shot("opening", 59.4, 1, 69, "red09"),
    "third": Shot("opening", 63, 4, 126, "third"),
    "red10": Shot("opening", 79.8, 1, 63, "red10"),
    "around": Shot("opening", 83, 3, 240, "around"),
    "red11": Shot("opening", 107, 1, 100, "red11"),
    "finale": Shot("opening", 110.34, 0.32, 118, "finale"),
}

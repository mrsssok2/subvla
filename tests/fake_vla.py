"""Stand-ins for the trained model. They show that pilot, labels and checks work, nothing about the skill of a real VLA."""
import numpy as np

from subvla_core.vla_io import ACTION, SHAPES, STATE

S, A = {n: i for i, n in enumerate(STATE)}, {n: i for i, n in enumerate(ACTION)}


class Base:
    def __init__(self):
        self.calls, self.dark = 0, []

    def plans(self, text, state, images, n, seed):
        assert state.shape == (len(STATE),) and {k: v.shape for k, v in images.items()} == SHAPES
        self.calls += 1
        self.dark.append({k for k, v in images.items() if not v.any()})
        out = np.zeros((n, 50, len(ACTION)), np.float32)
        out[:, :, A["arm_1"]:A["arm_3"] + 1] = (0.0, -170.0, 170.0)
        out[:, :, A["grip"]] = -1
        self.fill(out, text, state)
        return out


class Follower(Base):
    """Flies towards the goal in STATE."""
    lie = None                                  # "done" or "ask" from the start

    def fill(self, out, text, state):
        to = state[[S["goal_forward"], S["goal_left"], S["goal_up"]]] + (0, 0, 1.1)
        v = 0.9 * to
        out[:, :, :3] = v * min(1.0, 0.35 / max(1e-6, float(np.linalg.norm(v))))
        out[:, :, A["turn"]] = np.clip(np.degrees(np.arctan2(state[S["along_sin"]], state[S["along_cos"]])), -30, 30)
        if self.lie:
            out[:, :, A[self.lie]] = 1


class Playback(Base):
    """Plays the labels of a recorded demonstration, and corrects small position errors so that they do not add up."""
    def __init__(self, demo, sim):
        super().__init__()
        self.frames, self.sim = demo["frames"], sim
        self.actions = np.array([f["action"] for f in self.frames], np.float32)
        self.pos = np.array([f["pos"] for f in self.frames])

    def fill(self, out, text, state):
        i = min(int(round(self.sim.t / 0.2)), len(self.frames) - 1)
        rows = self.actions[np.minimum(np.arange(i, i + 50), len(self.frames) - 1)].copy()
        R = self.sim.R
        rows[:5, :3] += 1.0 * (R.T @ (self.pos[i] - self.sim.pos))
        yaw, want = (np.degrees(np.arctan2(M[1, 0], M[0, 0])) for M in (R, np.array(self.frames[i]["R"])))
        rows[:5, 3] += 1.0 * ((want - yaw + 180) % 360 - 180)
        out[:] = rows

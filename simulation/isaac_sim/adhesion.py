"""Bounded history-dependent rolling resistance. No externally applied wrench."""

import numpy as np


def update(state, rpm, dt):
    # Competing rates of rest recovery and slip renewal, exact for constant rates.
    rate = (
        1
        + np.abs(rpm[..., 0]) * 6 / 0.5
        + np.abs(rpm[..., 1]) * (np.pi * 0.065 / 60) / 0.0005
    )
    return state + (1 / rate - state) * (-np.expm1(-dt * rate))


class Adhesion:
    def __init__(self, view, wheel, ids, lanes):
        from axle_friction import raw_to_joint_nm

        self.view, self.wheel, self.ids = view, wheel, ids.cpu()
        self.props = view.get_dof_friction_properties().cpu().clone()
        self.base = self.props[:, wheel, :2].clone()
        self.amplitude = raw_to_joint_nm(
            "drive",
            np.array([lane["params"].get("adhesion_raw", 0) for lane in lanes])[:, None]
            / 3,
        )
        self.state = np.ones((len(lanes), 3))
        self.previous = None

    def step(self, feedback):
        import torch

        self.state = update(self.state, feedback[:, :, 1:3], 0.001)
        extra = self.state * self.amplitude
        if self.previous is None or np.max(abs(extra - self.previous)) > 0.0001:
            self.props[:, self.wheel, :2] = (
                self.base + torch.from_numpy(extra[:, :, None]).float()
            )
            self.view.set_dof_friction_properties(self.props, self.ids)
            self.previous = extra

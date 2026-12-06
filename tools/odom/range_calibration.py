"""LiDAR slant-range corrections in metres, selected on the raw measured range."""
import json
from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class RangeCalibration:
    near: float = 0.
    split: float | None = None
    far: float | None = None

    def __post_init__(self):
        if not np.isfinite(self.near):
            raise ValueError('Expected a finite near range bias')
        if (self.split is None) != (self.far is None):
            raise ValueError('Range split and far bias must be supplied together')
        if self.split is not None and (not np.isfinite([self.split, self.far]).all() or self.split <= 0):
            raise ValueError('Expected a positive finite range split and finite far bias')

    @classmethod
    def load(cls, path):
        data = json.loads(path.read_text())
        return cls(float(data['range_bias_m']), data.get('range_split_m'), data.get('far_range_bias_m'))

    @classmethod
    def from_metadata(cls, data):
        return cls(float(data.get('range_correction_m', 0.)),
                   float(data['range_split_m']) if 'range_split_m' in data else None,
                   float(data['far_range_correction_m']) if 'far_range_correction_m' in data else None)

    @classmethod
    def from_profile_metadata(cls, data):
        """A residual profile must declare the base correction, even when it is zero."""
        if ('range_correction_m' not in data
                or ('range_split_m' in data) != ('far_range_correction_m' in data)):
            raise ValueError('Face profile requires explicit base range correction metadata')
        return cls.from_metadata(data)

    def metadata(self):
        result = dict(range_correction_m=self.near)
        if self.split is not None:
            result.update(range_split_m=self.split, far_range_correction_m=self.far)
        return result

    def apply(self, ranges):
        bias = self.near if self.split is None else np.where(ranges > self.split, self.far, self.near)
        return ranges - bias

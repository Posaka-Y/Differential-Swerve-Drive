"""Bound tracker-to-host time using observations of shared events and a clock rate limit."""
from bisect import bisect_left
import math


def map_reference_clock(rows, sync_events, rate_bound_ppm):
    """Convert tracker_s to host_s; rate_bound_ppm bounds |d(host)/d(tracker)-1|."""
    rate = rate_bound_ppm * 1e-6
    if not math.isfinite(rate) or not 0 <= rate < 1:
        raise ValueError('Reference clock rate bound must be in [0, 1000000) ppm')
    stamps, lower, upper = [], [], []
    for row in sync_events:
        t, lo, hi = (float(row[k]) for k in ('tracker_s','host_before_s','host_after_s'))
        if not all(map(math.isfinite,(t,lo,hi))) or lo > hi or (stamps and t <= stamps[-1]):
            raise ValueError('Expected ordered tracker events with finite host time brackets')
        if not stamps:
            t0, host0 = t, lo
        stamps.append(t)
        lower.append((lo-host0)-(t-t0))
        upper.append((hi-host0)-(t-t0))
    if not stamps:
        raise ValueError('Need at least one common clock event')

    def tighten(i, j):
        slack = rate * abs(stamps[i]-stamps[j])
        lower[i] = max(lower[i], lower[j]-slack)
        upper[i] = min(upper[i], upper[j]+slack)
        if lower[i] > upper[i]:
            raise ValueError('Incompatible sync brackets or clock rate limit')
    for i in range(1,len(stamps)):
        tighten(i,i-1)
    for i in range(len(stamps)-2,-1,-1):
        tighten(i,i+1)

    converted = []
    max_bound = 0.
    extrapolated = set()
    for row in rows:
        t = float(row['tracker_s'])
        if not math.isfinite(t):
            raise ValueError('Expected a finite tracker capture time')
        i = bisect_left(stamps,t)
        # Tightening incorporates more distant events into the neighboring brackets.
        neighbors = range(max(0,i-1), min(len(stamps),i+1))
        lo = max(lower[j]-rate*abs(t-stamps[j]) for j in neighbors)
        hi = min(upper[j]+rate*abs(t-stamps[j]) for j in neighbors)
        nominal = host0+(t-t0)
        host = nominal+(hi+lo)/2
        # Include floating-point rounding in the reported conversion error.
        rounding = math.ulp(host) + math.ulp(nominal) + math.ulp(t-t0)
        max_bound = max(max_bound,(hi-lo)/2+rounding)
        if t < stamps[0] or t > stamps[-1]:
            extrapolated.add(t)
        converted.append(dict(row,host_s=host))
    return converted, dict(sync_events=len(stamps), rate_bound_ppm=rate_bound_ppm,
                           max_conversion_bound_ms=max_bound*1000,
                           extrapolated_timestamps=len(extrapolated))

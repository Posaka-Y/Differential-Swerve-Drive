"""Paired CAN3 timing sensitivity in us, not a reconstruction or a failure forecast."""
from bisect import bisect_left
from random import Random


def elapsed(count, fifo, polls, arrivals):
    # A ready 0x231..3 or COMMIT beats 0x2b1..3, which beat PERMISSION.
    # Once started, a frame occupies the wire until EOF + intermission.
    bus = -1000
    ready = polls[0]
    uplink = 0
    for i, duration in enumerate((240, 240, 240, 150, 177, 177, 177)[:count]):
        if not fifo or i in (0, 3, 4):
            width = 3 if fifo and i in (0, 4) else 1
            ready = polls[bisect_left(polls, max(bus, ready))] + 5*width
        while uplink < len(arrivals):
            start = max(bus, arrivals[uplink])
            if start >= ready and (i < 4 or start > max(bus, ready)):
                break
            bus = start + 307
            uplink += 1
        bus = max(bus, ready) + duration
    return polls[bisect_left(polls, bus)]


def main():
    for stress in (False, True):
        rng = Random(184927)
        groups = {(n, fifo): [] for n in (4, 7) for fifo in (False, True)}
        for trial in range(20000):
            # First poll includes work after staging. One in 20 ticks
            # includes a long gap. Stress repeats long gaps every poll.
            polls = [rng.randint(30, 110)]
            long_gap = rng.randrange(5) if trial % 20 == 0 else -1
            while polls[-1] < 6500:
                gap = rng.randint(300, 450) if stress or len(polls)-1 == long_gap else rng.randint(20, 110)
                polls.append(polls[-1]+gap)
            arrivals = sorted(rng.randint(-300, 2400) for _ in range(3))
            for key, samples in groups.items():
                samples.append(elapsed(*key, polls, arrivals))
        for key, samples in groups.items():
            samples.sort()
            print("stress" if stress else "nominal", *key,
                  "p50/p95/p99/max", *(samples[int(len(samples)*p)-1] for p in (.5, .95, .99, 1)),
                  ">=3000", f"{sum(t >= 3000 for t in samples)/len(samples):.3%}")


if __name__ == "__main__":
    main()

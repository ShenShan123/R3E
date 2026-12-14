"""Official plugin interface for the full baseline (scope/cache both disabled)."""

from my_method import choose_uncached


def choose(requests, required, verify):
    return choose_uncached(requests, required, verify)

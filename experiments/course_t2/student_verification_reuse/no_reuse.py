"""Expose the student selector with reuse and scope-filtering disabled."""

from my_method import choose as choose_with_default


def choose(requests, required, verify):
    return choose_with_default(requests, required, verify, reuse_results=False)

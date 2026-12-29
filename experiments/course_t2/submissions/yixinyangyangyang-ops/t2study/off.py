"""Disable filtering and reuse. Pass this file to the course --impl switch."""
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from my_method import select


def choose(requests, required, verify):
    return select(requests, required, verify, mode="off")

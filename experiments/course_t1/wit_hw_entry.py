"""Seed the optional Wit-HW smoke run and invoke the unmodified author CLI."""
from pathlib import Path
import random
import runpy
import sys

import numpy


upstream, data_dir, case_info = sys.argv[1:]
entry = Path(upstream) / "withw" / "run.py"
random.seed(2026)
numpy.random.seed(2026)
sys.path.insert(0, str(entry.parent))
sys.argv = [str(entry), "--data_dir", data_dir, "--case_info_file", case_info]
runpy.run_path(str(entry), run_name="__main__")

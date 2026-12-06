"""Run Tarsel on one case configuration.

This small entry point keeps Tarsel's original algorithm unchanged.  It only
replaces the hard-coded example in ``run.py`` with command-line parameters so
that a reproducible benchmark batch can use the same bug-info files as
Wit-HW.  Ground-truth labels are intentionally not read here.
"""

import argparse
import os
import time

from Input_Generator_Verilator import Tarsel_Input_Generator_Verilator
from Input_Simulator_Verilator import Tarsel_Input_Simulator_Verilator
from Tarsel_Bug_Loc_Verilator import Tarsel_Bug_Loc_Verilator


def main():
    parser = argparse.ArgumentParser(description="Run Tarsel on one RTL bug case")
    parser.add_argument("--case_info_file", required=True,
                        help="Path to the benchmark bug-info JSON file")
    parser.add_argument("--data_dir", required=True,
                        help="Directory in which Tarsel writes run artifacts")
    parser.add_argument("--delta_F", type=int, default=2,
                        help="Sampling window around the first failure (default: 2)")
    parser.add_argument("--delta_f", type=int, default=1,
                        help="Sampling step size (default: 1)")
    args = parser.parse_args()

    os.makedirs(args.data_dir, exist_ok=True)
    started = time.time()

    generator = Tarsel_Input_Generator_Verilator(args.data_dir, args.case_info_file)
    generator.generate_tarsel_input(args.delta_F, args.delta_f)
    input_files = generator.get_input_files()
    print("Tarsel sampled input files:")
    print(input_files)

    input_simulator = Tarsel_Input_Simulator_Verilator(
        args.data_dir, input_files, args.case_info_file
    )
    input_simulator.sim_buggy_and_correct_designs()

    locator = Tarsel_Bug_Loc_Verilator(
        args.data_dir, args.case_info_file, input_files,
        input_simulator.get_sim_data(),
    )
    locator.get_suspicious_rank()

    print(f"Tarsel time: {time.time() - started:.2f}")
    print(f"Tarsel artifacts: {args.data_dir}")


if __name__ == "__main__":
    main()

"""Compatibility for 1.0 command paths."""
import runpy
from pathlib import Path
import sys
sys.dont_write_bytecode=True
script=Path(__file__).resolve()
runpy.run_path(str(script.parents[2]/'code-insight'/'scripts'/script.name),run_name="__main__")

"""Run the full CA2 suite from an initialized OMNeT++/INET Bash shell."""
from pathlib import Path
import subprocess
import sys


if __name__ == "__main__":
    runner = Path(__file__).resolve().with_name("run_all_sims.sh")
    raise SystemExit(subprocess.call(["bash", runner.as_posix(), *sys.argv[1:]]))

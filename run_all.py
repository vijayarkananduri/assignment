import subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
cmd = [sys.executable, str(ROOT / "src" / "run_eval.py")] + sys.argv[1:]
raise SystemExit(subprocess.call(cmd))

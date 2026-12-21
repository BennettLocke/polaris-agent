"""Purchase notices on the existing test-room slot. Reuses the current Notice22 supervisor on B."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from desktop.lab18.deploy import main

if __name__ == "__main__":
    raise SystemExit(
        main(
            sys.argv[1] if len(sys.argv) > 1 else "verify", auto=True, knowledge=True, purchase=True
        )
    )

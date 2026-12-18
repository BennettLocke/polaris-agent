"""Installed outside the versioned runtime in the protected station directory."""

import sys
from pathlib import Path

root = Path(__file__).resolve().parent
sys.path.insert(0, str(root))
from desktop.updater import main

if __name__ == "__main__":
    sys.exit(main(root.parent))

"""Reuse the server's plain-text and quantity allowlist without importing the website."""

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def policy():
    nodes = ast.parse((ROOT / "website/preview.py").read_text("utf8")).body
    definitions = [
        n
        for n in nodes
        if (
            isinstance(n, ast.Assign)
            and isinstance(n.targets[0], ast.Name)
            and n.targets[0].id == "QUANTITY"
        )
        or (isinstance(n, ast.FunctionDef) and n.name == "safe")
    ]
    if len(definitions) != 2:
        raise RuntimeError("preview contract changed")
    return ("import re\n" + "\n".join(ast.unparse(n) for n in definitions) + "\n").encode("utf8")


if __name__ == "__main__":
    (ROOT / "build/Lab19/Core/policy19.py").write_bytes(policy())

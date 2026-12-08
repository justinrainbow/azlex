"""The MCP server's modules import without the pipeline extra (pymupdf): the wheel installs without it, and
scripts/smoke_wheel.py found get_legislature failing when a module it reaches imported pymupdf at the top."""

import subprocess
import sys

CODE = """
import sys
class Block:
    def find_spec(self, name, path=None, target=None):
        if name.split(".")[0] in ("pymupdf", "fitz"):
            raise ModuleNotFoundError(f"No module named {name!r}")
sys.meta_path.insert(0, Block())
import azlex_mcp.server, azlex_mcp.store
from azlex_tools.journals import member_changes
"""


def test_the_server_imports_without_pymupdf():
    done = subprocess.run([sys.executable, "-c", CODE], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr[-2000:]

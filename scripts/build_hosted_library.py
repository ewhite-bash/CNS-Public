"""Build the public skills library the hosted Assistant Mover MCP server serves (the bundled skills/ folder).

Run: python3 scripts/build_hosted_library.py <empty-or-existing-library-dir>
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from mover import library  # noqa: E402

lib = Path(sys.argv[1])
library.init(lib)
for d in sorted(Path(__file__).resolve().parent.parent.joinpath("skills").iterdir()):
    if (d / "SKILL.md").is_file():
        library.add(lib, d, replace=True)
library.write_index(lib)
print(len(library.list_skills(lib)), "skills in", lib)

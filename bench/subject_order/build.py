"""Build the sorter with the same JSON reader as --slice-documents."""
import argparse
from pathlib import Path
import shutil
import subprocess
import tempfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    here = Path(__file__).resolve().parent
    root = here.parent.parent
    # The server is a program. A separate build with another entry point
    # shares its reader without adding the sorter to the shipped executable.
    with tempfile.TemporaryDirectory() as folder:
        work = Path(folder)
        for name in ("workspace.blood", "package.lock"):
            shutil.copyfile(root / name, work / name)
        for manifest in root.glob("*/package.blood"):
            source = manifest.parent
            package = work / source.name
            package.mkdir()
            for file in source.glob("*.blood"):
                shutil.copyfile(file, package / file.name)
        server = work / "server"
        shutil.copyfile(here / "subjects.blood", server / "subjects.blood")
        shutil.copyfile(here / "main.blood", server / "subjects_main.blood")
        subprocess.run(["blood", "build", "--release", "sic.server.subjects.main", "-o", args.output.resolve()],
                       cwd=work, check=True)


if __name__ == "__main__":
    main()

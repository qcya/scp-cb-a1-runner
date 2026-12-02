"""Build both portable source formats from the editable working tree."""
import argparse
from pathlib import Path
import tempfile
import zipfile

TOOLS = Path(__file__).resolve().parent
ROOT = TOOLS.parent
RUNNER = ROOT / "runner"
SOURCE_EXTENSIONS = {".py", ".bb", ".json", ".md", ".txt", ".tsv"}


def source_files():
    files = {}
    for path in sorted(RUNNER.rglob("*")):
        if not path.is_file() or "__pycache__" in path.parts:
            continue
        if path.suffix not in SOURCE_EXTENSIONS:
            raise ValueError(f"Unexpected file in runtime source: {path.relative_to(RUNNER)}")
        files[path.relative_to(RUNNER).as_posix()] = path.read_text(encoding="utf-8")
    files["licenses/NOTICE.md"] = (ROOT / "NOTICE.md").read_text(encoding="utf-8")
    return dict(sorted(files.items()))


def write_zipapp(path, files):
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for name, source in files.items():
            entry = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            archive.writestr(entry, source.encode("utf-8"),
                             compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)


def source_literal(source):
    for quote in ("'", '"'):
        delimiter = quote * 3
        if delimiter not in source and not source.endswith((quote, "\\")):
            return "r" + delimiter + source + delimiter
    return "(\n" + "".join("    " + repr(line) + "\n" for line in source.splitlines(keepends=True)) + ")"


def write_single_file(path, files):
    with path.open("w", encoding="utf-8", newline="\n") as output:
        output.write((TOOLS / "portable_header.txt").read_text(encoding="utf-8"))
        for name, source in files.items():
            output.write(f"\n\n# {name}\nFILES[{name!r}] = {source_literal(source)}\n")
        output.write((TOOLS / "portable_footer.txt").read_text(encoding="utf-8"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "dist")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    files = source_files()
    with tempfile.TemporaryDirectory(dir=args.output) as folder:
        stage = Path(folder)
        write_zipapp(stage / "SCP-A1-Source.pyz", files)
        write_single_file(stage / "SCP_A1.py", files)
        for file in sorted(stage.iterdir()):
            target = args.output / file.name
            file.replace(target)
            print(target)


if __name__ == "__main__":
    main()

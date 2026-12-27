#!/usr/bin/env python3
"""Assemble a portable build tree without modifying the upstream source files."""
import argparse
from pathlib import Path
import shutil

HERE = Path(__file__).resolve().parent
TARGETS = ("x64", "linux-arm64")


def inputs(target):
    roots = {"base": HERE.parent, "common": HERE / "common", "target": HERE / target,
             target: HERE / target}
    seen = set()
    for line in (HERE / "files.tsv").read_text(encoding="utf-8").splitlines():
        origin, name = line.split("\t")
        path = Path(name)
        if path.is_absolute() or ".." in path.parts or path in seen:
            raise ValueError(f"Invalid or duplicate manifest entry {name!r}")
        seen.add(path)
        if origin in TARGETS and origin != target:
            continue
        root = roots[origin]
        src = root / path
        if not src.is_file() or src.resolve() != src or not src.is_relative_to(root):
            raise ValueError(f"Missing file or unexpected link at {src}")
        yield src, path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", choices=TARGETS)
    parser.add_argument("output", type=Path, help="new directory for this build")
    args = parser.parse_args()
    files = list(inputs(args.target))
    if args.output.exists() or args.output.is_symlink():
        parser.error(f"Choose a new output directory. {args.output} already exists.")
    args.output.mkdir(parents=True)
    for src, name in files:
        dest = args.output / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dest)
        dest.chmod(0o755 if name.suffix == ".sh" or name.name == "xtr" else 0o644)
    print(f"Prepared {len(files)} files for {args.target} in {args.output}")


if __name__ == "__main__":
    main()

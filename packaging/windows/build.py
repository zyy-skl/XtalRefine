"""Build the offline Windows installer from the 3.1 x64 release ZIP."""
from pathlib import Path
import argparse
import hashlib
import shutil
import subprocess
import tempfile
import zipfile

HERE = Path(__file__).resolve().parent
BASE = 'XtalRefine-portable-3.1-windows-x64'
SETUP = 'XtalRefine-Portable-3.1-Setup-x64.exe'
PIN = '57b09ea89438bc8a7d615017f9af5b04f7e657fbad9f0cc5094f8d60e0fa9f99'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def stage(archive, work):
    if sha(archive) != PIN:
        raise SystemExit('Use the published Windows x64 ZIP for Portable 3.1.')
    with zipfile.ZipFile(archive) as z:
        z.extractall(work)
    root = work / BASE
    manifest = root / 'SHA256SUMS'
    names = {p.relative_to(root).as_posix() for p in root.rglob('*') if p.is_file()}
    expected = {name: h for h, name in (s.split('  ', 1) for s in manifest.read_text().splitlines())}
    if set(expected) | {'SHA256SUMS'} != names or any(sha(root / n) != h for n, h in expected.items()):
        raise SystemExit('Portable payload checksum failed.')
    for tool in ('launcher', 'probe'):
        subprocess.run(['sh', HERE / f'build-{tool}.sh', root], check=True)
    for name in ('XtalRefine.exe', 'XtrProbe.exe'):
        expected[name] = sha(root / name)
        names.add(name)
    manifest.write_text(''.join(f'{expected[n]}  {n}\n' for n in sorted(expected)), encoding='ascii')
    root.rename(work / 'payload')
    # Only the files shipped in this installer may be removed on uninstall.
    paths = [Path(n) for n in sorted(names)]
    dirs = sorted({d for p in paths for d in p.parents if d != Path('.')},
                  key=lambda p: (-len(p.parts), p.as_posix()))
    with (work / 'remove.nsh').open('w', encoding='utf-8') as out:
        for verb, entries in [('Delete', paths), ('RMDir', dirs)]:
            for p in entries:
                rel = str(p).replace('/', chr(92))
                print(f'{verb} "$INSTDIR{chr(92)}{rel}"', file=out)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('zip', type=Path)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    dest = args.out / SETUP
    if dest.exists():
        raise SystemExit('Use a new output directory.')
    with tempfile.TemporaryDirectory(dir=args.out.resolve()) as tmp:
        work = Path(tmp)
        stage(args.zip, work)
        shutil.copyfile(HERE / 'installer.nsi', work / 'installer.nsi')
        subprocess.run(['makensis', '-V3', '-INPUTCHARSET', 'UTF8', 'installer.nsi'],
                       cwd=work, check=True)
        (work / SETUP).rename(dest)
    print(sha(dest), dest)


if __name__ == '__main__':
    main()

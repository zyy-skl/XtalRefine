#!/usr/bin/env python3
"""Repackage the two pinned Linux binaries for dpkg, without executing them."""
import argparse
import hashlib
import io
import os
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import tarfile
import tempfile

HERE = Path(__file__).resolve().parent
NAME = 'xtalrefine-portable'
VERSION = '3.1-1'
ARCHIVES = {
    'amd64': ('x64', 62, '58b27e22c96b75368c8ab69eae337db0001dd0b8dda9c89f08920b0026f6b28b'),
    'arm64': ('arm64', 183, 'bfc6ab8a567c75c1c93485fc08deafb843cfad568d08c9575f08ad921b4f7ebe'),
}
LAUNCHER = '''#!/bin/sh
set -eu
launcher=$(readlink -f -- "$0")
exec "${launcher%/*}/../lib/xtalrefine-portable/xtr" "$@"
'''
CONTROL = """Package: xtalrefine-portable
Version: {version}
Architecture: {arch}
Section: science
Priority: optional
Maintainer: honghaocao838 <271555076+honghaocao838@users.noreply.github.com>
Homepage: https://github.com/honghaocao838/XtalRefine
Installed-Size: {size}
Depends: bash, coreutils, mawk | gawk | original-awk, ca-certificates, libc6 (>= 2.17), libgcc-s1, libgssapi-krb5-2, libicu74 | libicu72 | libicu76 | libicu70 | libicu78, libssl3t64 | libssl3, libstdc++6, tzdata, zlib1g
Description: full-matrix least-squares refinement of single-crystal structures
 XtalRefine Portable 3.1 includes a private .NET 8 runtime, reference
 tables and a synthetic example. It supports CPU FP64 and compatible
 NVIDIA GPUs. Native GPU FP64 also requires CUDA 12 cuBLAS and cuBLASLt.
"""


def stage_payload(src, dest, arch):
    tag, machine, digest = ARCHIVES[arch]
    base = f'XtalRefine-portable-3.1-linux-{tag}'
    # Extract the exact bytes that passed validation, even if the input changes.
    data = (src / (base + '.tar.gz')).read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        raise SystemExit(f'SHA-256 mismatch for {base}.tar.gz')
    with tarfile.open(fileobj=io.BytesIO(data), mode='r:gz') as archive:
        for member in archive:
            parts = PurePosixPath(member.name).parts
            if (not member.isfile() or len(parts) < 2 or parts[0] != base
                    or '..' in parts):
                raise SystemExit(f'Unexpected tar member {member.name!r}')
            out = dest.joinpath(*parts[1:])
            out.parent.mkdir(parents=True, exist_ok=True)
            with archive.extractfile(member) as source, out.open('xb') as target:
                shutil.copyfileobj(source, target)
            out.chmod(0o755 if member.mode & 0o111 or out.name == 'createdump' else 0o644)
    header = (dest / '.dotnet/dotnet').read_bytes()[:20]
    if header[:6] != b'\x7fELF\x02\x01' or int.from_bytes(header[18:20], 'little') != machine:
        raise SystemExit(f'Unexpected .NET host for {arch}')
    subprocess.run(['sha256sum', '-c', '--strict', '--quiet', 'SHA256SUMS'],
                   cwd=dest, check=True)


def build(src, output, arch):
    filename = f'{NAME}_{VERSION}_{arch}.deb'
    with tempfile.TemporaryDirectory(dir=output) as temp:
        root = Path(temp) / 'root'
        payload = root / 'usr/lib' / NAME
        stage_payload(src, payload, arch)
        bindir = root / 'usr/bin'
        bindir.mkdir()
        (bindir / 'xtalrefine').write_text(LAUNCHER)
        (bindir / 'xtalrefine').chmod(0o755)
        meta = root / 'DEBIAN'
        meta.mkdir()
        app = '0.14.0-beta.1+portable.3.1' + ('.arm64' if arch == 'arm64' else '')
        for template, target in [('postinst.sh', meta / 'postinst'),
                                 ('hardware.sh', bindir / 'xtalrefine-hardware')]:
            text = (HERE / template).read_text()
            target.write_text(text.replace('@ARCH@', arch).replace('@VERSION@', VERSION)
                              .replace('@APP@', app))
            target.chmod(0o755)
        docs = root / 'usr/share/doc' / NAME
        docs.mkdir(parents=True)
        (docs / 'copyright').write_text(
            (payload / 'LICENSE.txt').read_text() +
            '\nSee /usr/lib/xtalrefine-portable/licenses/ for data notices.\n'
            'The .NET license and third-party notices are in\n'
            '/usr/lib/xtalrefine-portable/.dotnet/{LICENSE,ThirdPartyNotices}.txt.\n')
        (docs / 'README.md').write_text((HERE / 'README.md').read_text())
        (docs / 'examples').symlink_to('../../../lib/xtalrefine-portable/examples')
        size = 0
        with (meta / 'md5sums').open('w') as sums:
            for path in sorted((root / 'usr').rglob('*')):
                if path.is_symlink() or path.is_dir():
                    size += 1
                    continue
                size += (path.stat().st_size + 1023) // 1024
                # dpkg --verify uses this legacy field. The portable manifest is SHA-256.
                md5 = hashlib.md5(path.read_bytes(), usedforsecurity=False).hexdigest()
                sums.write(f'{md5}  {path.relative_to(root)}\n')
        (meta / 'control').write_text(CONTROL.format(version=VERSION, arch=arch, size=size))
        epoch = int(os.environ.get('SOURCE_DATE_EPOCH', '1798329600'))
        for path in [root, *root.rglob('*')]:
            if not path.is_symlink():
                path.chmod(0o755 if path.is_dir() or path.stat().st_mode & 0o111 else 0o644)
            os.utime(path, (epoch, epoch), follow_symlinks=False)
        deb = Path(temp) / filename
        subprocess.run(['dpkg-deb', '--root-owner-group', '-Zgzip', '-z6',
                        '--build', root, deb], check=True,
                       env=dict(os.environ, SOURCE_DATE_EPOCH=str(epoch)))
        deb.chmod(0o644)
        deb.replace(output / filename)
        print(hashlib.sha256((output / filename).read_bytes()).hexdigest(), ' ', filename, sep='')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archives', type=Path, help='directory with the original 3.1 tar.gz files')
    parser.add_argument('--out', type=Path, default=Path('dist'))
    parser.add_argument('--arch', choices=ARCHIVES, help='default builds both architectures')
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    for architecture in [args.arch] if args.arch else ARCHIVES:
        build(args.archives, args.out, architecture)

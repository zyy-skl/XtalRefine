"""Check CUDA ELF target and host-referenced entry points without a GPU."""
from pathlib import Path
import re
import struct
import sys


def kernels(image, target):
    # CUDA ELF64 ABI 7 stores SM in the low flags byte. ABI 8 uses the next.
    if len(image) < 64 or image[:6] != b'\x7fELF\x02\x01' or struct.unpack_from('<H', image, 18)[0] != 190:
        raise ValueError('Expected a 64-bit little-endian CUDA ELF image')
    offset = {7: 48, 8: 49}.get(image[8])
    if not offset or image[offset] != target:
        raise ValueError(f'Unexpected CUDA image architecture or ABI for sm_{target}')
    start, = struct.unpack_from('<Q', image, 40)
    size, count, index = struct.unpack_from('<HHH', image, 58)
    if size != 64 or not 0 < index < count or start + count * size > len(image):
        raise ValueError('Invalid ELF section table')
    a, n = struct.unpack_from('<QQ', image, start + size * index + 24)
    names = image[a:a + n]
    entries = set()
    for i in range(count):
        off, = struct.unpack_from('<I', image, start + size * i)
        name = names[off:names.index(b'\0', off)]
        if name.startswith(b'.text.'):
            entries.add(name[6:].decode('ascii'))
    return entries


def ozaki_only(name):
    # All global kernels behind the >= 80 guards in src/kernels.cu.
    return 'ozaki' in name or name in {'normal_reduce_splitk_v12', 'precompute_jac_factors_v14'}


def unavailable(name, target):
    if target < 80 and ozaki_only(name):
        return True
    return target < 70 and name in {
        'cholesky_solve_vec_coop_v14', 'cholesky_panel256_trsm_coop_v14',
        'cholesky_coop_solve_v15',
    }


def required_entries(target=80):
    src = Path(__file__).resolve().parents[1] / 'src'
    literal = re.compile(r'cuModuleGetFunction\(\s*out\s+\w+\s*,\s*module\s*,\s*"(\w+)"\s*\)')
    names = set()
    for path in src.glob('*.cs'):
        names.update(literal.findall(path.read_text(encoding='utf-8')))
    if not names:
        raise ValueError('No literal cuModuleGetFunction entries found')
    # Dynamic names assembled in Gpu.FoldKernel, InvFoldKernel and InvWindowKernel.
    names.add('win_inv_jac0_v25')
    for f in (1, 2, 4):
        names.update(f'{p}{f}_v25' for p in ('inv_fc', 'inv_jac', 'win_inv_jac'))
        for c in (0, 1):
            names.add(f'trial_{f}{c}_v23')
            if f < 4:
                names.add(f'trial32_{f}{c}_v24')
            names.update(f'jac_{f}{c}{w}_v23' for w in (0, 1))
    return {name for name in names if not unavailable(name, target)}


if __name__ == '__main__':
    image, target = Path(sys.argv[1]), int(sys.argv[2])
    expected = required_entries(target)
    actual = kernels(image.read_bytes(), target)
    forbidden = sorted(name for name in actual if unavailable(name, target))
    if forbidden:
        sys.exit(f'Unsupported kernels in sm_{target} image {image}: {forbidden}')
    missing = expected - actual
    if missing:
        sys.exit(f'Missing CUDA kernels in {image}: {sorted(missing)}')
    print(f'PASS sm_{target} CUDA ELF, {len(expected)} host-referenced kernels')

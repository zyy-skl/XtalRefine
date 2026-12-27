#!/usr/bin/env python3
"""Exercise the installed report's classifier and configure path without a GPU."""
from pathlib import Path
import os
import subprocess
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
SCRIPT = (HERE / 'hardware.sh').read_text()
POSTINST = (HERE / 'postinst.sh').read_text()


class Report(unittest.TestCase):
    def classify(self, rows, arch='amd64'):
        functions = SCRIPT.split('\ncpu=$(cpu_model)', 1)[0].replace('@ARCH@', arch)
        return subprocess.run(['/bin/sh', '-c', functions + '\nclassify'], input=rows,
                              text=True, capture_output=True, check=True).stdout

    def test_cpu_and_unknown(self):
        self.assertIn('CPU FP64 fallback', self.classify(''))
        self.assertIn('none detected', self.classify(''))
        result = self.classify('Unidentified device, [N/A]\n')
        self.assertIn('SM unknown', result)
        self.assertIn('mode unknown', result)
        self.assertNotIn('Ozaki-7', result)

    def test_multi_gpu(self):
        rows = ('GeForce GTX 1080 Ti, 6.1\nNVIDIA A800, 8.0\n'
                'GeForce RTX 3090, 8.6\nOld card, 5.2\n')
        lines = self.classify(rows).splitlines()
        self.assertIn('GTX 1080 Ti (sm_61) - native GPU FP64', lines[0])
        self.assertIn('A800 (sm_80) - Ozaki-7 if', lines[1])
        self.assertIn('RTX 3090 (sm_86) - Ozaki-7 if', lines[2])
        self.assertIn('84 KiB', lines[2])
        self.assertIn('no embedded kernel', lines[3])

    def test_coverage(self):
        for cc in ('8.7', '12.1'):
            self.assertIn('no embedded kernel', self.classify('ARM device, ' + cc))
            self.assertIn('Ozaki-7 if', self.classify('ARM device, ' + cc, 'arm64'))
        for cc in ('10.0', '10.3', '12.0'):
            self.assertIn('Ozaki-7 if', self.classify('GPU, ' + cc))

    def test_configure(self):
        # Replace fixed absolute paths in a private test copy only.
        with tempfile.TemporaryDirectory() as work:
            reporter = Path(work) / 'report'
            smi = Path(work) / 'nvidia-smi'
            smi.write_text('#!/bin/sh\n[ -z "$XTR_CUDA_BIN" ] || exit 1\necho "Test GPU, 8.6"\n')
            smi.chmod(0o755)
            reporter.write_text(SCRIPT.replace('/usr/bin/nvidia-smi', str(smi))
                                .replace('@ARCH@', 'amd64').replace('@VERSION@', '3.1-1'))
            reporter.chmod(0o755)
            post = POSTINST.replace('/usr/bin/xtalrefine-hardware', str(reporter))
            post = post.replace('@ARCH@', 'amd64').replace('@VERSION@', '3.1-1')
            env = dict(os.environ, XTR_CUDA_BIN='must-be-cleared', DPKG_ROOT='')
            def configure():
                return subprocess.run(['/bin/sh', '-c', post, 'postinst', 'configure'],
                                      text=True, capture_output=True, check=True,
                                      env=env, timeout=10).stdout
            output = configure()
            self.assertIn('3.1-1', output)
            self.assertIn('CPU:', output)
            self.assertIn('Test GPU (sm_86)', output)
            self.assertIn('xtalrefine --doctor', output)
            reporter.write_text('#!/bin/sh\nexit 2\n')
            self.assertIn('Hardware check unavailable', configure())


if __name__ == '__main__':
    unittest.main()

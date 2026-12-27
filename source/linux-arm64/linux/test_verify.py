"""Offline routing checks for verify.sh. Never invokes a real GPU or driver."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from test_bench import FAKE_DOTNET

HERE = Path(__file__).resolve().parent
MOCK = r'''
import io, os, sys
from pathlib import Path
mode = os.environ["XTR_MATH"]
sm = os.environ["TEST_SM"]
args = sys.argv[2:]
assert os.environ["CUDA_VISIBLE_DEVICES"] == "GPU-test"
with open(os.environ["CALLS"], "a") as f:
    print(mode, Path(args[0]).name, file=f)
if args[0] in ("--device-info", "--gpu-check"):
    fusion = int((mode!="fp64" or os.getenv("XTR_V3_FUSION")=="1") and os.getenv("XTR_UNFUSED")!="1")
    if os.environ["TEST_SCENARIO"]=="bad-fusion":
        fusion = 1-fusion
    print(f"XTR_MATH={mode} sm_{sm} fusion_allowed={fusion} cublas=120604 MOCK")
    if (args[0]=="--gpu-check" and fusion and mode=="fp64" and
            os.environ["TEST_SCENARIO"]!="missing-fusion"):
        for real in (0,1):
            for ext in (-1,8):
                print(f"V3 FP64 fusion realOnly={real} ext={ext} weighted J, H and b agree")
    if os.environ["TEST_SCENARIO"] == "probe-error":
        sys.exit(2)
    sys.exit(0)
if args[0] == "--gpu-matrix":
    print("{}")
    sys.exit(0)
if args[0].endswith("twin.ins"):
    assert mode == "fp64"
    sys.stdin = io.StringIO("\t".join(args) + "\nQUIT\n")
    sys.argv[2:] = ["--worker","--backend","gpu"]
'''

class Verification(unittest.TestCase):
    def run_script(self, sm, scenario="ok", gpu="GPU-test", fusion="0", unfused="0"):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            linux = root / "linux"
            linux.mkdir()
            for name in ("verify.sh", "bench.py"):
                shutil.copyfile(HERE / name, linux / name)
            shutil.copytree(HERE.parent / "examples", root / "examples")
            dll = linux / "bin/Release/net8.0/XtalRefine.dll"
            dll.parent.mkdir(parents=True)
            dll.write_text("test")
            dotnet = root / "dotnet"
            # Feed the existing mock worker with the one-shot argv for FP64.
            fake = FAKE_DOTNET.replace("sm_80 ", "sm_{sm} ")
            if scenario == "bad-basf":
                fake = fake.replace("0.35000038", "0.68")
            dotnet.write_text("#!" + sys.executable + "\n" + MOCK + fake)
            dotnet.chmod(0o700)
            smi = root / "nvidia-smi"
            smi.write_text("#!/bin/sh\necho '0, OTHER GPU, GPU-0, 555.0, 16384 MiB'\nexit 1\n")
            smi.chmod(0o700)
            calls = root / "calls"
            env = dict(os.environ, PATH=tmp + os.pathsep + os.environ["PATH"],
                       CUDA_VISIBLE_DEVICES=gpu, XTR_V3_FUSION=fusion, XTR_UNFUSED=unfused,
                       TEST_SM=str(sm), TEST_SCENARIO=scenario, CALLS=str(calls))
            out = root / "check results"
            run = subprocess.run(["bash", str(linux / "verify.sh"), str(out)], env=env,
                                 capture_output=True, text=True, timeout=15)
            if gpu != "GPU-test":
                self.assertFalse(calls.exists())
                return run.returncode
            sequence = calls.read_text().splitlines()
            self.assertEqual(sequence[0], "fp64 --device-info")
            if scenario != "ok":
                return run.returncode
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            self.assertIn("555.0", (out / "nvidia-smi.log").read_text())
            summary = json.loads((out / "twin/summary.json").read_text())
            if sm < 80:
                self.assertEqual(sequence[1:], ["fp64 --gpu-check", "fp64 twin.ins"])
                self.assertAlmostEqual(summary["basf1"], 0.35, places=5)
                self.assertFalse((out / "matrix.json").exists())
            else:
                self.assertEqual(sequence[1:5], [f"{mode} --gpu-check" for mode in
                                                ("fp64","ozaki-normal","ozaki-chol","ozaki7")])
                self.assertEqual(sequence[5], "fp64 --gpu-matrix")
                self.assertEqual(summary["total"]["eligible"], 1)

    def test_device_routing(self):
        for sm in (60, 61, 70, 75, 80, 86, 87, 89, 90, 100, 103, 120, 121):
            with self.subTest(sm=sm):
                self.run_script(sm)

    def test_verify_fusion(self):
        for sm in (61,86):
            self.run_script(sm, fusion="1")
            self.run_script(sm, fusion="1", unfused="1")
        for bad in ("bad-fusion","missing-fusion"):
            self.assertNotEqual(self.run_script(86, bad, fusion="1"), 0)

    def test_failures(self):
        self.assertNotEqual(self.run_script(75, "bad-basf"), 0)
        self.assertNotEqual(self.run_script(75, "probe-error"), 0)
        self.assertNotEqual(self.run_script(99, "unknown"), 0)
        self.assertNotEqual(self.run_script(90, gpu="0,1"), 0)

if __name__ == "__main__":
    unittest.main()

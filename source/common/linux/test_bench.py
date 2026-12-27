"""Offline fixtures only. No driver, .NET runtime or GPU is called."""
from pathlib import Path
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

import bench

# Capture the worker wire protocol on stdin. The fake filesystem uses upstream headers.
FAKE_DOTNET = r'''
import sys, os, hashlib, json
from pathlib import Path
env = os.environ
assert sys.argv[2:] == ["--worker","--backend","gpu"]
mode = env["XTR_MATH"]
what = env["TEST_SCENARIO"]
alt = mode != "fp64"
if what == "no-marker":
    print("__XTR_WORKER_READY__\tCPU FP64",flush=True)
    sys.exit(0)
fusion = int((alt or env.get("XTR_V3_FUSION") == "1") and env["XTR_UNFUSED"] != "1")
if what == "bad-fusion" and not alt:
    fusion = 1-fusion
print(f"XTR_MATH={mode} sm_80 fusion_allowed={fusion} MOCK")
print("__XTR_WORKER_READY__\tMOCK",flush=True)
for command in sys.stdin:
    if command == "QUIT\n":
        break
    if command == "--memory\n":
        print("__XTR_MEMORY__\t800,1000,30,2048,70",flush=True)
        continue
    args=command.rstrip("\n").split("\t")
    assert args[1:3] == ["--backend","gpu"]
    d=Path(args[args.index("--output")+1]).parent
    ins=Path(args[0])
    n=int(args[args.index("--cycles")+1])
    assert "--require-convergence" in args
    if what == "crash" and alt:
        sys.exit(2)
    if what == "worker-error" and alt:
        print("__XTR_WORKER_DONE__\t2", flush=True)
        continue
    def sha(p):
        return hashlib.sha256(p.read_bytes()).hexdigest()
    bad = what == "review" and alt
    u=dict(termination_reason="cycle_limit" if bad else "shift_tests_passed",covariance_valid=True,
           accepted_cycles=n,requested_cycles=n,arithmetic="GPU FP64 structure factors.",
           independent_parameters=2,restraint_Jacobian_rank=0)
    r=dict(input_sha256=sha(ins),hkl_sha256=sha(ins.with_suffix(".hkl")),
           retained_reflections=32,refined_reflections=32)
    (d/"run.uncertainty-summary.json").write_text(json.dumps(u))
    (d/"run.reflection-summary.json").write_text(json.dumps(r))
    (d/"run.reflection_selection.csv").write_text("wrong" if alt and what == "selection" else "0,0,1")
    (d/"run.cycles.csv").write_text("R1_all,wR2,GooF,R1_observed\n"+"0.01,0.02,1.05,0.01\n"*n)
    scale = "NaN" if what=="nan" and alt else ("1.02" if what=="drift" and alt else "1.01")
    (d/"run.parameters.csv").write_text("parameter,value,standard_uncertainty,last_shift,shift_over_su,xl_parameter\n"
          f"scale(F),{scale},1e-5,0,0,OSF\nBASF1,0.35000038,3.8e-7,1e-15,0,BASF 1\n")
    print("__PROFILE__\twall_cov=1.2\tgpu_rhs=0.1")
    print("__XTR_WORKER_DONE__\t"+("3" if bad else "0"),flush=True)
'''


class Offline(unittest.TestCase):
    def run_mock(self, scenario, *args):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            out = root / "trial data"
            dotnet = root / "dotnet"
            dotnet.write_text("#!" + sys.executable + "\n" + FAKE_DOTNET)
            dotnet.chmod(0o700)
            dll = root / "stand-in.dll"
            dll.write_text("test")
            argv = ["bench", "--dll", str(dll), "--out", str(out), "--gpu", "0",
                    "--detail", "1", "--cycles", "20", "--repeats", "1", *args]
            with (patch.dict(os.environ, PATH=tmp, TEST_SCENARIO=scenario),
                  patch.object(sys, "argv", argv), patch.object(bench, "info", return_value={}),
                  contextlib.redirect_stdout(io.StringIO())):
                rc = bench.main()
            def lines(filename):
                return [json.loads(line) for line in (out / filename).read_text().splitlines()]
            return rc, lines("jobs.jsonl"), lines("pairs.jsonl"), json.loads((out / "summary.json").read_text())

    def test_roundtrip(self):
        rc, rows, pairs, s = self.run_mock("ok", "--repeats", "2", "--unfused", "--against", "ozaki-chol")
        self.assertEqual(rc, 0)
        self.assertEqual([r["mode"] for r in rows if not r["warmup"]],
                         ["fp64", "ozaki-chol", "ozaki-chol", "fp64"])
        self.assertEqual(rows[1]["profile"]["gpu_rhs"], 0.1)
        self.assertEqual(rows[1]["worker_buffer_bytes"]["peak"], 1000)
        self.assertEqual(len(pairs), s["total"]["eligible"])
        self.assertGreater(s["total"]["sum_fp64_over_sum_candidate"], 0)

    def test_fusion_opt_in(self):
        for disable in (False, True):
            with self.subTest(disable=disable), patch.dict(os.environ, XTR_V3_FUSION="1", XTR_UNFUSED="0"):
                rc, _, _, summary = self.run_mock("ok", *(["--unfused"] if disable else []))
                self.assertEqual(rc, 0)
                self.assertEqual(summary["unfused"], disable)
        with patch.dict(os.environ, XTR_V3_FUSION="1", XTR_UNFUSED="1"):
            rc, _, _, summary = self.run_mock("ok")
            self.assertEqual(rc, 0)
            self.assertTrue(summary["unfused"])

    def test_failure_retention(self):
        for scenario in ("no-marker", "bad-fusion", "crash", "worker-error", "review", "drift", "nan", "selection"):
            with self.subTest(scenario=scenario):
                rc, rows, pairs, summary = self.run_mock(scenario)
                self.assertEqual(rc, 1)
                self.assertEqual(len(rows), 4)
                self.assertTrue(pairs[0]["issues"])
                self.assertIsNone(summary["total"]["sum_fp64_over_sum_candidate"])


if __name__ == "__main__":
    unittest.main()

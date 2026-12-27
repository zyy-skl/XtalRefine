#!/usr/bin/env python3
"""Exercise an extracted XtalRefine package with CUDA devices hidden.

Run on the package's target platform with Python 3.9 or later:
    python test_cpu_fallback.py path/to/unpacked-package

Uses the bundled synthetic twin example. All outputs live in a temporary
directory. No driver, cuBLAS, network access or external data are required.
"""
import argparse
import csv
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import tempfile


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def read_table(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def check_model(folder, name, reference=None):
    def result(suffix):
        return folder / (name + "." + suffix)

    info = json.loads(result("uncertainty-summary.json").read_text(encoding="utf-8-sig"))
    expected = {
        "arithmetic": "CPU FP64 normal equations and Cholesky.",
        "active_observations": 32, "independent_parameters": 2, "normal_rank": 2,
        "requested_cycles": 2, "accepted_cycles": 2, "termination_reason": "cycle_limit",
        "covariance_valid": True,
    }
    for key, value in expected.items():
        require(info.get(key) == value, f"{name}: wrong {key}")
    cycles = read_table(result("cycles.csv"))
    params = read_table(result("parameters.csv"))
    require([row["cycle"] for row in cycles] == ["1", "2"], f"{name}: unexpected cycles")
    require(len(params) == 2, f"{name}: unexpected parameter count")
    basf = [p for p in params if p["parameter"] == "BASF1"]
    require(len(basf) == 1, f"{name}: missing or duplicate BASF1")
    for field, measured, target in [
        ("R1_all", cycles[-1]["R1_all"], 0.00014446915931325011),
        ("BASF1", basf[0]["value"], 0.34974645572824159),
    ]:
        require(math.isclose(float(measured), target, rel_tol=0.0, abs_tol=1e-10),
                f"{name}: unexpected {field}")
    for suffix in ("cycles.csv", "parameters.csv", "res"):
        data = result(suffix).read_bytes()
        require(data, f"{name}: empty {suffix}")
        if reference:
            require(data == (folder / (reference + "." + suffix)).read_bytes(),
                    f"{name}: {suffix} differs from explicit CPU on this host")


def job(name, backend=None):
    args = ["twin.ins", "--cycles", "2", "--no-map", "--output", name]
    if backend:
        args += ["--backend", backend]
    return args


def check_package(root, folder):
    launcher = root / ("xtr.cmd" if os.name == "nt" else "xtr")
    require(launcher.is_file(), "Pass the unpacked package directory containing the launcher")
    for ext in (".ins", ".hkl"):
        shutil.copyfile(root / "examples" / ("twin" + ext), folder / ("twin" + ext))
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("XTR_")}
    env.update(CUDA_VISIBLE_DEVICES="-1", DOTNET_PROCESSOR_COUNT="2")

    def run(args, code=0, lines=()):
        if os.name == "nt":
            # The package path is passed via an environment variable. Arguments
            # here are fixed test tokens, and worker requests go through stdin.
            env["XTR_TEST_LAUNCHER"] = str(launcher)
            command = 'cmd.exe /d /s /v:off /c ""%XTR_TEST_LAUNCHER%" ' + " ".join(args) + '"'
        else:
            command = [str(launcher), *args]
        payload = "".join("\t".join(parts) + "\n" for parts in lines)
        proc = subprocess.run(command, cwd=folder, env=env, input=payload, text=True,
                              encoding="utf-8", errors="replace", timeout=180,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        label = " ".join(args)
        require(proc.returncode == code, f"{label}: exit {proc.returncode}, expected {code}")
        text = proc.stdout
        if code == 2:
            require("ERROR:" in text and "[CPU FP64]" not in text and
                    "__XTR_WORKER_READY__" not in text, f"{label}: expected a strict failure")
        return text

    doctor = run(["--doctor"])
    require("CPU" in doctor and "GPU arithmetic check passed" not in doctor,
            "Diagnostics did not report CPU fallback")
    for name, mode in [("explicit", "cpu"), ("default", None), ("auto", "auto")]:
        text = run(job(name, mode))
        require("[CPU FP64]" in text and "[CUDA" not in text, f"{name}: wrong backend")
        warnings = [s for s in text.splitlines() if "CPU" in s and "WARNING" in s.upper()]
        require(bool(warnings) == (mode != "cpu"), f"{name}: unexpected fallback notice")
        check_model(folder, name, None if mode == "cpu" else "explicit")

    run(job("strict", "gpu"), code=2)
    run(["--compare", *job("compare")], code=2)
    run(["--gpu-check"], code=2)
    run(["--worker", "--backend", "gpu"], code=2)

    # A rejected GPU-only request must leave the CPU worker usable.
    text = run(["--worker", "--backend", "auto"], lines=[
        ["--ping"], job("first"), job("rejected", "gpu"), job("last", "cpu"), ["QUIT"],
    ])
    events = [line for line in text.splitlines() if line.startswith("__XTR_")]
    require(events == ["__XTR_WORKER_READY__\tCPU FP64", "__XTR_PONG__",
                       "__XTR_WORKER_DONE__\t0", "__XTR_WORKER_DONE__\t2",
                       "__XTR_WORKER_DONE__\t0"], "Unexpected worker protocol or recovery")
    require(text.count("[CPU FP64]") == 2 and "[CUDA" not in text, "Wrong worker backend")
    for name in ("first", "last"):
        check_model(folder, name, "explicit")
    for name in ("strict", "compare", "rejected"):
        for suffix in ("res", "parameters.csv", "cycles.csv", "uncertainty-summary.json"):
            require(not (folder / (name + "." + suffix)).exists(),
                    f"{name}: GPU-only failure published {suffix}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="xtr fallback ") as tmp:
        check_package(args.package.resolve(), Path(tmp))
    print("PASS: CPU FP64 auto/default/explicit, twin results, diagnostics, strict GPU "
          "failures and worker recovery with CUDA devices hidden.")


if __name__ == "__main__":
    main()

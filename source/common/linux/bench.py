#!/usr/bin/env python3
"""Pair Linux GPU workers on identical INS/HKL data. See BENCH.md."""
import argparse
from contextlib import suppress
import csv
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import select
import statistics
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
TWIN = HERE.parent / "examples/twin.ins"
AGAINST = ("ozaki7", "ozaki-normal", "ozaki-chol")
DONE = "__XTR_WORKER_DONE__\t"
READY = "__XTR_WORKER_READY__\t"


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def write(path, obj):
    path.write_text(json.dumps(obj, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def record(path, obj):
    with path.open("a", encoding="utf-8") as f:
        print(json.dumps(obj, allow_nan=False), file=f)


def info(*cmd):
    try:
        proc = subprocess.run(cmd, text=True, capture_output=True, timeout=15)
        return {"code": proc.returncode, "stdout": proc.stdout, "stderr": proc.stderr}
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"error": str(exc)}


def finite(value):
    f = float(value)
    if not math.isfinite(f):
        raise ValueError(f"non-finite output {value!r}")
    return f


class Worker:
    """One CUDA context. Consume binary pipes with a deadline even on partial lines."""
    def __init__(self, cfg, mode):
        self.mode, self.cfg, self.p = mode, cfg, None
        self.buf = b""

    def read(self, token, logfile, start):
        lines = []
        deadline = start + self.cfg.timeout
        with logfile.open("xb") as log:
            while True:
                left = deadline - time.monotonic()
                if left <= 0:
                    raise TimeoutError(f"timeout waiting for {token.strip()}")
                if b"\n" not in self.buf:
                    if not select.select([self.p.stdout], [], [], left)[0]:
                        raise TimeoutError(f"timeout waiting for {token.strip()}")
                    data = os.read(self.p.stdout.fileno(), 65536)
                    if not data:
                        raise RuntimeError(f"worker closed before {token.strip()} (see {logfile})")
                    log.write(data)
                    self.buf += data
                    continue
                line, self.buf = self.buf.split(b"\n", 1)
                lines.append(line.decode("utf-8", "replace").rstrip("\r"))
                if lines[-1].startswith(token):
                    return lines, (time.monotonic() - start) * 1000

    def start(self, directory):
        env = dict(os.environ, XTR_MATH=self.mode, XTR_DETAIL=str(self.cfg.detail),
                   CUDA_VISIBLE_DEVICES=self.cfg.gpu, XTR_UNFUSED=str(int(self.cfg.unfused)))
        start = time.monotonic()
        self.p = subprocess.Popen(["dotnet", str(self.cfg.dll), "--worker", "--backend", "gpu"],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT, env=env)
        lines, ms = self.read(READY, directory / "startup.log", start)
        markers = [s for s in lines if s.startswith("XTR_MATH=")]
        self.device = lines[-1][len(READY):].strip()
        fusion = int(not self.cfg.unfused and
                     (self.mode != "fp64" or env.get("XTR_V3_FUSION") == "1"))
        if (len(markers) != 1 or markers[0].split()[0] != "XTR_MATH=" + self.mode
                or f"fusion_allowed={fusion}" not in markers[0].split()
                or not self.device or self.device.startswith("CPU")
                or any("Falling back to CPU" in s or "Worker warm-up incomplete" in s for s in lines)):
            raise RuntimeError(f"invalid worker identity for {self.mode}, see {directory}/startup.log")
        write(directory / "startup.json", dict(device=self.device, marker=markers[0], startup_ms=ms))

    def job(self, case, directory, row):
        args = [str(case), "--backend", "gpu", "--cycles", str(self.cfg.cycles),
                "--require-convergence", "--output", str(directory / "run")]
        if not self.cfg.with_map:
            args.append("--no-map")
        row.update(device=self.device, args=args)
        start = time.monotonic()
        self.p.stdin.write(("\t".join(args) + "\n").encode())
        self.p.stdin.flush()
        lines, ms = self.read(DONE, directory / "worker.log", start)
        code = int(lines[-1][len(DONE):])
        row.update(code=code, wall_ms=ms)
        if code not in (0, 3):
            raise ValueError(f"worker exit {code}, see {directory}/worker.log")
        profiles = [s for s in lines if s.startswith("__PROFILE__\t")]
        if len(profiles) != 1:
            raise ValueError("expected exactly one stage profile")
        row["profile"] = {key: finite(val) for key, val in
                          (s.split("=", 1) for s in profiles[0].split("\t")[1:])}
        if self.cfg.detail and not any(k.startswith("gpu_") for k in row["profile"]):
            raise ValueError("missing GPU event times")

        # Query after DONE so the reply does not affect wall or profiler timings.
        start = time.monotonic()
        self.p.stdin.write(b"--memory\n")
        self.p.stdin.flush()
        memory, _ = self.read("__XTR_MEMORY__\t", directory / "memory.log", start)
        fields = ("retained", "peak", "freed_cumulative", "cache_limit", "pinned")
        values = list(map(int, memory[-1].split("\t")[1].split(",")))
        if len(values) != len(fields):
            raise ValueError("invalid worker memory report")
        row["worker_buffer_bytes"] = dict(zip(fields, values))

    def close(self):
        if self.p is None:
            return
        try:
            self.p.stdin.write(b"QUIT\n")
            self.p.stdin.flush()
            self.p.wait(timeout=5)
        except (OSError, subprocess.TimeoutExpired):
            self.p.kill()
            self.p.wait()
        finally:
            with suppress(BrokenPipeError):
                self.p.stdin.close()
            self.p.stdout.close()


def table(folder, name):
    with (folder / ("run." + name + ".csv")).open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def parameters(folder):
    data = table(folder, "parameters")
    return ([(r["parameter"], r["xl_parameter"]) for r in data],
            [finite(r["value"]) for r in data],
            [finite(r["standard_uncertainty"]) for r in data])


def inspect(row, cycles, expected, smoke):
    d = Path(row["directory"])
    u = json.loads((d / "run.uncertainty-summary.json").read_text())
    r = json.loads((d / "run.reflection-summary.json").read_text())
    row.update(termination=u["termination_reason"], covariance=u["covariance_valid"],
               accepted=u["accepted_cycles"], arithmetic=u["arithmetic"],
               workload={k: r.get(k) for k in ("input_sha256", "hkl_sha256", "fab_sha256",
                         "sqf_sha256", "retained_reflections", "refined_reflections")})
    row["workload"].update(selection=digest(d / "run.reflection_selection.csv"),
                           parameters=u["independent_parameters"], rank=u["restraint_Jacobian_rank"])
    if not u["arithmetic"].startswith("GPU "):
        raise ValueError("unverified GPU job")
    if (r["input_sha256"] != expected["ins"] or r["hkl_sha256"] != expected["hkl"]
            or u["requested_cycles"] != cycles or r["retained_reflections"] <= 0):
        raise ValueError("unexpected inputs, reflection count or cycle budget")
    history = table(d, "cycles")
    if len(history) != row["accepted"]:
        raise ValueError("inconsistent cycle count")
    row["last_cycle"] = {k: finite(history[-1][k]) for k in ("R1_all", "R1_observed", "wR2", "GooF")} if history else {}
    if row["covariance"] is True:
        labels, v, su = parameters(d)
        if not labels or len(labels) != u["independent_parameters"] or min(su) < 0:
            raise ValueError("invalid parameter values, labels or uncertainties")
        if smoke:
            row["basf1"] = v[[label[0] for label in labels].index("BASF1")]
            if abs(row["basf1"] - 0.35) > 1e-4:
                raise ValueError("synthetic twin BASF1 differs from 0.35")


def compare(a, b, cfg):
    result = {"case": a["case"], "repeat": a["repeat"], "against": b["mode"], "issues": []}
    issues = result["issues"]
    for row in (a, b):
        if "error" in row:
            issues.append(row["mode"] + ": " + row["error"])
        elif (row["code"] or row["termination"] != "shift_tests_passed"
              or row["accepted"] != cfg.cycles or row["covariance"] is not True):
            issues.append(row["mode"] + ": " + row["termination"] + " or incomplete budget/covariance")
    if "error" in a or "error" in b:
        return result
    for attr in ("workload", "device", "accepted", "termination", "covariance"):
        if a[attr] != b[attr]:
            issues.append("different " + attr)
    for count in ("n_cycles", "n_attempts", "n_trials", "n_solves", "n_normals"):
        if a["profile"].get(count, 0) != b["profile"].get(count, 0):
            issues.append("different " + count)
    if a["covariance"] is not True or b["covariance"] is not True:
        return result
    la, va, sa = parameters(Path(a["directory"]))
    lb, vb, sb = parameters(Path(b["directory"]))
    if la != lb:
        issues.append("parameter order/labels differ")
        return result
    def differences(name, x, y):
        delta = [abs(i - j) for i, j in zip(x, y)]
        if any(d > cfg.atol + cfg.rtol * abs(i) for i, d in zip(x, delta)):
            issues.append(name + " tolerance")
        norm = math.hypot(*x)
        result[name] = dict(max_abs=max(delta), rel_l2=math.hypot(*delta) / norm if norm else None)

    differences("values", va, vb)
    differences("su", sa, sb)
    if a["last_cycle"] and b["last_cycle"]:
        result["cycle_abs_delta"] = {k: abs(v - b["last_cycle"][k]) for k, v in a["last_cycle"].items()}
        differences("cycle", list(a["last_cycle"].values()), list(b["last_cycle"].values()))
    if "basf1" in a and abs(a["basf1"] - b["basf1"]) >= 1e-7:
        issues.append("synthetic twin BASF1 disagreement")
    if not issues:
        result.update(fp64_ms=a["wall_ms"], candidate_ms=b["wall_ms"],
                      fp64_over_candidate=a["wall_ms"] / b["wall_ms"])
    return result


def block(cfg, cases, mode, rep):
    root = cfg.out / f"r{rep:03d}-{mode}"
    root.mkdir()
    worker = Worker(cfg, mode)
    failure = None
    measured = []
    try:
        try:
            worker.start(root)
        except (OSError, RuntimeError) as e:
            failure = str(e)
        for i, (case, expected) in enumerate(cases):
            bad_warmup = False
            for j in range(cfg.warmups + 1):
                warmup = j < cfg.warmups
                d = root / f"c{i:04d}" / (f"warm-{j}" if warmup else "measured")
                row = dict(case=i, repeat=rep, mode=mode, warmup=warmup, directory=str(d))
                if failure:
                    row["error"] = failure
                else:
                    d.mkdir(parents=True)
                    try:
                        worker.job(case, d, row)
                        inspect(row, cfg.cycles, expected, case == TWIN)
                    except (OSError, RuntimeError, KeyError, TypeError, ValueError, csv.Error) as e:
                        row["error"] = str(e)
                        if "code" not in row or isinstance(e, (TimeoutError, RuntimeError)):
                            failure = str(e)
                if warmup:
                    bad_warmup |= "error" in row
                else:
                    if bad_warmup:
                        row.setdefault("error", "warmup failed")
                    measured.append(row)
                record(cfg.out / "jobs.jsonl", row)
    finally:
        worker.close()
    return measured


def summarize(pairs):
    valid = [p for p in pairs if not p["issues"]]
    return {"pairs": len(pairs), "eligible": len(valid),
            "sum_fp64_over_sum_candidate": (sum(p["fp64_ms"] for p in valid)
                                       / sum(p["candidate_ms"] for p in valid)) if valid else None,
            "median_fp64_over_candidate": statistics.median(p["fp64_over_candidate"] for p in valid) if valid else None}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="new, private output directory")
    parser.add_argument("--dll", type=Path, default=HERE / "bin/Release/net8.0/XtalRefine.dll")
    parser.add_argument("--gpu", default=os.environ.get("CUDA_VISIBLE_DEVICES", "0"))
    for name, default in (("repeats", 4), ("warmups", 1), ("cycles", 20), ("timeout", 900)):
        parser.add_argument("--" + name, type=int, default=default)
    parser.add_argument("--detail", type=int, choices=(0, 1), default=0)
    parser.add_argument("--against", choices=AGAINST, default=AGAINST[0])
    parser.add_argument("--unfused", action="store_true", default=os.environ.get("XTR_UNFUSED")=="1",
                        help="finalize the Jacobian on both paths, overriding XTR_V3_FUSION")
    parser.add_argument("--with-map", action="store_true")
    parser.add_argument("--atol", type=finite, default=1e-9)
    parser.add_argument("--rtol", type=finite, default=1e-8)
    parser.add_argument("cases", nargs="*", type=Path)
    cfg = parser.parse_args()
    cfg.dll, cfg.out = cfg.dll.resolve(), cfg.out.resolve()
    cfg.cases = [p.resolve() for p in cfg.cases] or [TWIN]
    if min(cfg.repeats, cfg.warmups, cfg.cycles, cfg.timeout) < 1 or min(cfg.rtol, cfg.atol) < 0:
        parser.error("counts must be positive and tolerances nonnegative")
    if not cfg.gpu or "," in cfg.gpu or cfg.gpu == "-1":
        parser.error("select exactly one GPU index or UUID with --gpu")
    if not cfg.dll.is_file() or cfg.out.exists():
        parser.error("build the DLL first and choose an unused --out directory")
    if any(c in str(p) for c in "\t\r\n" for p in [cfg.out, *cfg.cases]):
        parser.error("paths must not contain tabs or line breaks")
    cases = []
    for case in cfg.cases:
        hkl = case.with_suffix(".hkl")
        if case.suffix.lower() != ".ins" or not case.is_file() or not hkl.is_file():
            parser.error(f"need .ins with same-stem .hkl: {case}")
        cases.append((case, dict(ins=digest(case), hkl=digest(hkl))))
    cfg.out.mkdir(parents=True, mode=0o700)
    write(cfg.out / "manifest.json", dict(
        config=json.loads(json.dumps(vars(cfg), default=str)), platform=platform.platform(),
        dotnet=info("dotnet", "--list-runtimes"), gpu_status=info("nvidia-smi", "-q"),
        cpu=info("lscpu"), dll_sha256=digest(cfg.dll), bench_sha256=digest(Path(__file__)),
        workload=[dict(path=str(case), **hashes) for case, hashes in cases],
        env={k: os.getenv(k) for k in ("DOTNET_PROCESSOR_COUNT", "XTR_WORKER_CACHE_MB", "CUDA_DEVICE_ORDER",
                                      "CUDA_VISIBLE_DEVICES", "CUDA_LAUNCH_BLOCKING", "CUBLAS_WORKSPACE_CONFIG",
                                      "XTR_V3_FUSION")}))
    pairs = []
    for rep in range(cfg.repeats):
        order = (cfg.against, "fp64") if rep % 2 else ("fp64", cfg.against)
        batch = {mode: block(cfg, cases, mode, rep) for mode in order}
        for a, b in zip(batch["fp64"], batch[cfg.against]):
            pair = compare(a, b, cfg)
            record(cfg.out / "pairs.jsonl", pair)
            pairs.append(pair)
            print(json.dumps(pair), flush=True)
    total = summarize(pairs)
    write(cfg.out / "summary.json", dict(against=cfg.against, unfused=cfg.unfused, total=total, cases=[
        dict(path=str(case), **summarize([p for p in pairs if p["case"] == i]))
        for i, (case, _) in enumerate(cases)]))
    print(json.dumps(total))
    return int(total["eligible"] != total["pairs"])


if __name__ == "__main__":
    sys.exit(main())

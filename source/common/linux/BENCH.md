# Linux GPU paired measurements

Run these commands from the source root after building the Linux DLL. Use Python 3.10+ and a single allocated GPU per run. A GPU index or UUID can be set with `--gpu`. Without this option the harness uses a single inherited `CUDA_VISIBLE_DEVICES` value, or device 0 when unset. In a scheduled job keep the scheduler's allocation. Use an unused output directory on local storage.

```bash
# No .NET process or GPU needed for this mock protocol test.
python3 linux/test_bench.py

# Hardware smoke check. Default input is examples/twin.ins, 20 cycles.
bash run.sh bench --out /tmp/xtr-twin --repeats 1 --detail 1

# Normal matrix comparison. Disable fusion for a common finalized Jacobian.
bash run.sh bench --out /tmp/xtr-normal --unfused --against ozaki-normal \
    --repeats 4 --cycles 20 /data/case1.ins /data/case2.ins

# End-to-end comparison with default optimizations and maps.
bash run.sh bench --out /tmp/xtr-full --with-map \
    --repeats 4 --cycles 20 /data/case1.ins /data/case2.ins
```

Repeat on each available GPU with sm_80 or later in the build. Record MIG or virtualization settings. For older devices use the FP64 verification path in `bash run.sh verify NEW_DIR` only. For direct device comparisons, prefer an unshared full GPU. Keep the case order, build, driver/toolkit where feasible, CPU allocation, output flags, environment and local storage comparable. Check `nvidia-smi` for unexpected concurrent load or power limits. The tiny twin checks functionality. Use representative inputs spanning parameter counts, reflection counts and restraint complexity for performance conclusions.

## What changes in each pair

The reference is always `fp64`. Each candidate selects products for which Ozaki-7 is allowed when the corresponding code path executes.

| `--against` | Normal matrix | Blocked Cholesky update | Covariance product |
| --- | --- | --- | --- |
| `ozaki-normal` | Ozaki-7 | FP64 | FP64 |
| `ozaki-chol` | Ozaki-7 | Ozaki-7 | FP64 |
| `ozaki7` (default) | Ozaki-7 | Ozaki-7 | Ozaki-7 |

Use `--unfused` for stage comparisons. By default the candidate can fuse Jacobian finalization and packing where supported. The FP64 path defaults to a finalized Jacobian. Set `XTR_V3_FUSION=1` to fuse FP64 projection, weighting and RHS for eligible single-domain jobs. `--unfused` or `XTR_UNFUSED=1` overrides this setting. The device banner reports eligibility. The profile counter `n_v3_fused` reports actual fused windows, and is absent on fallback paths including twins. With the opt-in enabled, `bash run.sh verify NEW_DIR` checks the weighted Jacobian, matrix and RHS against the unfused path for real and complex scattering, with and without extinction. These are whole-refinement comparisons. Rounding can affect later iterations. Use the separate `--gpu-matrix M P REPEATS` command for identical resident matrix inputs. Small cases may never enter the blocked update or covariance branch.

## How to read results

- Every repetition runs one worker per mode sequentially. Even repetitions starting at zero use FP64 first and odd repetitions reverse the order. The worker starts with `--backend gpu` and every job also forces GPU. The harness verifies the mode and fusion banner before READY. No worker fallback is permitted. Each model gets one warm-up job by default, then a measured job. Warm-ups have independent outputs. The default is four repetitions. Set `--warmups`, `--repeats`, `--cycles` and `--timeout` (seconds per protocol response, default 900) to adjust.
- Each `.ins` needs the matching `.hkl` in the same folder and any applicable mask companions. Inputs are opened for reading. Each job writes to a new result stem under the private output directory. Detailed CSV exports are retained. Ensure enough disk space for all warm-up and measured outputs. Maps are off by default. Keep the output private because it contains model data, paths, logs and hardware identifiers.
- `manifest.json` includes the precise settings, tool snapshots, file hashes and device allocation. Each worker has `startup.log` and, on success, `startup.json`. `jobs.jsonl` records all jobs, including warm-ups and errors. Wall time in ms starts when the job is sent and ends when the worker replies DONE. It includes parsing, refinement, output and worker cleanup. Startup, external validation and the subsequent memory query are separate. The reported buffer peak excludes memory outside the worker allocator, such as CUDA context and library workspaces.
- `--detail 0` collects host stage timings and counters. `--detail 1` adds CUDA event timing and synchronization overhead. Use separate runs for detailed profiles and primary wall-time comparisons. The raw `__PROFILE__` line is in each measured job's `worker.log` and parsed into `jobs.jsonl`. Stage timers use milliseconds. Counts have `n_` or `calls_` prefixes. GPU work and auxiliary host tasks may overlap.
- `pairs.jsonl` lists issues, final parameter and standard uncertainty errors, and absolute differences of last-cycle R1, wR2 and GooF. Parameter labels and ordering must agree. The harness checks the input hashes against the manifest, compares mask hashes, reflection selection audit hashes, counts, restraint ranks and iteration counters between modes. The twin requires BASF1 within 0.0001 of 0.35 and a paired difference below 0.0000001.
- Eligibility requires no execution errors, full accepted cycles, valid covariance, both strict shift checks passed and matching workloads. For each final parameter, standard uncertainty and last-cycle indicator the screening rule is `abs(candidate - reference) <= atol + rtol * abs(reference)`, default `--atol 1e-9 --rtol 1e-8`. Choose and report thresholds before running the suite. This generic mixed-unit filter does not establish structural equivalence. Review warnings, displacement tensors, restraints and difference maps separately.
- `summary.json` reports eligible and attempted pair counts by case and overall. The primary metric is summed FP64 time divided by summed candidate time over eligible pairs. A value above 1 favors the candidate. A median of paired ratios is included. Zero eligible pairs give a null ratio. Report exclusions and their causes alongside all speed statements. The process returns 1 for any excluded measured pair, 2 for invalid arguments and 0 if all measured pairs qualify.

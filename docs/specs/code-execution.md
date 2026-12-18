# Specification: Isolated Code Execution for Programming Assignments

**Issue:** #10 · **Parent:** #4 · **Status:** Approved at specification level (D-018 in `docs/DECISIONS.md`); deferred, and gated on the feasibility spike in §9
**Depends on:** file ingestion (#6) for submission files, grading (#8) for assignment definitions · **Feeds:** grading (#8) as evidence only

This document turns issue #10 into a design and a threat model. **No code-execution feature may be implemented until the owner approves this specification** (issue requirement), and the recommended runner must first pass the spike in §9 on the owner's Windows machine. The owner answered the decisions in section 11 on PR #26 (recorded as D-018). Approval is at specification level only: it does not authorize implementing optional or deferred parts early. The choice of runtime is **not** made yet: it is made only after the spike passes.

This is ROADMAP Phase 5 work. The first course (18.01SC) has no programming assignments, so nothing here blocks earlier phases.

## 1. Threat model
**Assets to protect:** the host operating system and its files; the user's home directory; the application database and file store (`data/`); API keys and other secrets (`.env`, the OS credential store); other running processes; the local network and the internet (as a target of abuse); the responsiveness of the main application.

**Attacker:** the code being run. In this application that is usually the user's own submission, so deliberate attacks are unlikely. But the runner will also see code the user did not write: starter code and tests from course packages, files copied from the internet, AI-generated code, and dependencies. A careless loop or a fork bomb is far more likely than an exploit, and the design must make both harmless. **All code, archives, build files, dependency lists and test inputs are treated as hostile** (requirement 2).

**What the attacker may try:**

| Attack | Example |
|---|---|
| Read host files | `open("C:/Users/me/.ssh/id_rsa")`, `../../data/app.db`, symlinks in an uploaded archive |
| Write or damage host files | overwrite the database, plant files in the startup folder |
| Steal secrets | read environment variables, `.env`, credential stores |
| Use the network | download payloads, send data out, scan the LAN, call cloud metadata addresses |
| Exhaust resources | infinite loops, memory bombs, fork bombs, filling the disk, huge output |
| Escape the boundary | exploit the runtime, the kernel or the container engine |
| Tamper with results | overwrite the test harness, print fake "all tests passed" lines, exit with a forged status |
| Persist | leave processes or files behind for the next run |

**Out of scope:** attacks that need a compromised host already, side channels (timing, Spectre-class), and protecting the submission's confidentiality from the user who owns it.

## 2. Requirements (from the issue, made concrete)
1. Student code never runs in the application process or directly on the host (requirement 1). The backend only talks to a **runner** through a narrow interface.
2. A dedicated isolation boundary with least privilege. A plain container is **not** assumed to be sufficient on its own; §4 says what each option protects against.
3. **No network** by default. The first release has no way to turn it on.
4. Nothing from the host is visible inside except a fresh, per-run workspace containing copies of the submission, the tests and the harness. No home directory, no `data/`, no secrets, no environment variables beyond a fixed minimal set.
5. Limits on CPU time, wall-clock time, memory, number of processes or threads, disk usage in the workspace, number of files and output size.
6. Ephemeral workspaces, deleted after success, failure, timeout or crash.
7. Pinned runtimes, identified by content hash. No dependency installation at run time.
8. The submission cannot choose commands, images, limits or mounts. Those come from the assignment definition, which the user approves when creating the assignment.
9. Results are labelled as partial evidence: passing tests do not prove correctness or quality (requirement 10).

## 3. Runner interface
```python
class Runner(Protocol):
    name: str
    version: str
    def available(self) -> RunnerStatus: ...          # installed? working? why not?
    def run(self, job: RunJob, *, cancel: CancelToken) -> RunResult: ...
```

- **`RunJob`**: runtime ID and hash, the files (bytes, with sanitized relative names), the test specification, limits. Built by the backend from the assignment definition and the submission version; never from submission content.
- **`RunResult`**: outcome (below), per-test results, stdout and stderr (each capped, default 64 KB, with a `truncated` flag), exit status, resource usage where the runner can measure it, runner name and version, runtime hash, and start and end times.
- **Outcomes are distinct** (functional requirement): `passed`, `failed` (tests ran, some failed), `error` (the code raised or exited non-zero outside a test), `timeout`, `memory_limit`, `output_limit`, `resource_limit` (processes, disk, files), `rejected` (input failed validation before running), `infrastructure_error` (the runner itself failed). Infrastructure errors never count against the submission.
- **Result integrity:** test results are read from a results file written by the harness into a location the harness controls, not by parsing the submission's stdout. A submission that prints "PASSED" changes nothing. Where the runner allows it, the harness and tests are mounted read-only.

## 4. Isolation options on the target machine (Windows)
Answers open question 2. The owner's machine runs Windows. These are the realistic options:

| Option | Boundary | Windows setup | Languages | Network off | Limits | Assessment |
|---|---|---|---|---|---|---|
| **A. WebAssembly runtime** (Wasmtime through its Python package) running an interpreter compiled to WASI | The WebAssembly sandbox: the guest can only see directories explicitly granted, has no sockets, no subprocesses, and memory is bounded by the runtime | `pip install` only, no admin rights, no virtualization | Python (CPython builds for WASI exist; CPython lists WASI as a supported platform), later others that compile to WASI | Yes, by construction (no socket API is granted) | Memory cap per instance; CPU via fuel or epoch interruption; wall clock enforced by the host; output and file sizes enforced by our code | **Recommended first.** Strong, simple boundary, works the same on Windows, macOS and Linux. Limits: pure-Python only (no C extensions such as NumPy unless a WASI build exists), no threads, no `subprocess`, slower than native. |
| **B. Container engine** (Docker Desktop or Podman Desktop, both using WSL 2 on Windows) with a hardened profile, ideally with gVisor (`runsc`) as the container runtime | Linux namespaces and cgroups inside the WSL 2 virtual machine; gVisor adds a user-space kernel that shrinks the attack surface | Install Docker/Podman Desktop and WSL 2 (admin rights, virtualization enabled). Docker Desktop's licence is free for personal use but not for larger companies. | Any language with an image | Yes (`--network none`) | cgroups: CPU, memory, PIDs; read-only root; size-limited tmpfs workspace | **Second step**, for languages that WASI can't serve (C/C++ with a real compiler, Java, packages with native code). Heavier to install and to keep updated. |
| **C. Windows Sandbox** | A throwaway Hyper-V virtual machine | Windows Pro/Enterprise/Education only; one sandbox at a time; slow start; awkward to automate | Whatever is copied in | Yes (config option) | Coarse | Not recommended: not available on Home editions and poorly suited to automation. |
| **D. Remote sandbox service** | The provider's isolation | Account and API key | Many | Provider-dependent | Provider-dependent | Possible later (open question 3), but it sends code off the machine, needs consent like #7 §6, and adds cost. Not for the first release. |
| **E. Plain subprocess with OS limits** | None worth the name on Windows (Job Objects limit resources but not file or network access) | Nothing | Any installed | No | Partial | **Rejected.** This is "direct host execution" with extra steps. |

**Decision (X2):** Option A is the candidate to test in the spike, not a commitment. If the spike shows it cannot enforce the required isolation and limits on the owner's Windows machine, it is not used, and code execution **never falls back to Option E or any other ordinary host subprocess**. If it passes, start with **Option A for Python**, behind the `Runner` interface; add **Option B** only when a course needs another language, and treat it as optional (the app detects whether Docker/Podman is installed and explains what is missing).

### 4.1 Option A in detail
- **Runtime:** a pinned CPython-for-WASI binary (`python.wasm` plus its standard library), identified by SHA-256, stored under `data/runtimes/` and verified before every run. It is downloaded once from a URL listed in configuration and checked against the pinned hash, or built in CI and attached to a release. A mismatched hash refuses to run.
- **Engine settings:** a new `Store` per run; memory limit (default 256 MB); fuel or epoch interruption for CPU (epoch ticks from a host timer thread give a reliable wall-clock cut-off); no WASI sockets; arguments and environment set by the runner only (`PYTHONHASHSEED=0`, `PYTHONDONTWRITEBYTECODE=1`, nothing else).
- **Filesystem:** a fresh temporary directory per run, created under `data/tmp/runs/<run_id>/` with a random name, pre-opened as `/work` (read-write, for the submission and scratch files) and `/harness` (read-only where the runtime supports it, otherwise copied and re-verified by hash after the run). Nothing else is pre-opened. A file-count and total-size check runs after the run and during it when the run is long.
- **Process separation:** the Wasmtime engine itself runs in a separate worker process (the same mechanism as file parsing, #6 §8), so a runtime crash or a memory blow-up in the engine cannot take down the API. The API stays responsive (acceptance criterion).
- **What A cannot do:** run code that needs threads, sockets, subprocesses or C extensions. Assignments that need these are marked "needs a container runner" and cannot run until Option B exists.

### 4.2 Option B in detail (later)
`docker run` (or Podman) with: a pinned image by digest; `--network none`; `--read-only` root filesystem; a `tmpfs` workspace with a size limit; `--pids-limit`, `--memory`, `--memory-swap` equal to memory, `--cpus`; `--cap-drop ALL`; `--security-opt no-new-privileges`; the default seccomp profile; a non-root user; no volume mounts other than the per-run workspace; `--runtime runsc` when gVisor is available. The container engine's own socket is never exposed to the container. The image is built from a Dockerfile in the repository that installs only the language toolchain and the harness.

## 5. Assignment configuration
An assignment item of type `code` (#8 §3) has a **runner specification**, created or confirmed by the user when the assignment is set up, never taken from submission files:

```json
{
  "runner": "wasi-python",
  "runtime": "cpython-wasi-3.x@sha256:…",
  "entry": "solution.py",
  "tests": {"kind": "io", "cases": [{"name": "small", "stdin_file": "t1.in", "expected_stdout_file": "t1.out", "compare": "exact_trimmed"}]},
  "limits": {"wall_seconds": 10, "memory_mb": 256, "output_kb": 64, "files": 200, "disk_mb": 50},
  "network": "none"
}
```

Test kinds in the first release: **`io`** (stdin → expected stdout, with exact, trimmed or numeric-tolerance comparison) and **`unit`** (a harness that imports the submission and runs test functions, reporting results through the results file). Limits are bounded by global maxima in settings; an assignment cannot raise them beyond those.

## 6. Running a submission
1. The user clicks **Run tests** on a submitted version (requirement: user initiates execution). Nothing runs automatically on upload.
2. **Validation before any work:** allowed file extensions for the runtime; file count and total size; names normalized and checked against path traversal (no absolute paths, no `..`, no drive letters, no reserved Windows names, no symlinks or hard links when unpacking archives); archives checked with the same rules as course packages (#5 §6.3). Failures produce `rejected` with the reason.
3. The runner creates the workspace, copies files in, runs each test with its limits, collects results, and deletes the workspace in a `finally` block. A startup task deletes any leftover run directories after a crash.
4. The result is stored (§7) and shown, with a banner: **"Tests are partial evidence. Passing them doesn't prove the solution is correct or complete."**

Runs use the in-process job worker (#5 D3) with **one concurrent run** by default, and can be cancelled.

## 7. Records and grading integration
`code_runs`: `id`, `submission_id`, `submission_version_hash`, `assignment_item_id`, `runner_name`, `runner_version`, `runtime_hash`, `runner_spec_json` (the exact specification used), `outcome`, `tests_passed`, `tests_total`, `results_json` (per test: name, outcome, time, truncated output), `resource_usage_json`, `started_at`, `finished_at`, `requested_by` (always the user in this version).

These are academic records and follow the retention rules of #6 §4.2 and #8 §5.1 (`RESTRICT` foreign keys, tombstones on permanent deletion). The audit log records each run.

**Grading uses runs as evidence, not as the grade** (issue dependency): the grading pipeline (#8 §6) may include the latest run's per-test results as evidence for a code item. The model still judges requirements, partial credit and quality, and an evaluation that relied on tests says which run it used. Test results alone never produce a score.

## 8. Updating runtimes safely
Answers open question 4.
- Runtimes and images are **pinned by hash** in a manifest in the repository (`runners/manifest.json`). Updating means changing the manifest in a pull request, which the owner reviews like any other change.
- The app never downloads "latest". A new runtime is fetched, verified against the manifest hash and kept next to the old one; existing results keep pointing at the runtime they used, so results stay reproducible (acceptance criterion).
- Third-party packages, if a course needs them, are **vendored into the runtime bundle** at build time from a lock file with hashes, never installed at run time. The first release supports the Python standard library only.
- Security updates for Wasmtime (a Python dependency) follow the normal dependency update process.

## 9. Feasibility spike (before implementation)
A short, separate PR with a throwaway script, run by the owner on their Windows machine, must show that Option A:
1. installs with `pip` alone and runs a pinned `python.wasm` printing "hello";
2. kills an infinite loop at the wall-clock limit and a memory bomb at the memory limit, leaving the host process healthy;
3. cannot read a file outside the pre-opened workspace (absolute path, `..`, a symlink created inside);
4. cannot open a network connection;
5. cannot spawn a process;
6. cleans up the workspace after success, failure and timeout;
7. starts a run in an acceptable time (target under 2 seconds).
If any of these fails on Windows, the owner decides between Option B, deferring code execution, or a remote sandbox. Running code as an ordinary host subprocess is never an option. The spike also measures the default limits (X6) against the actual runtime.

**Fail closed (X6):** the limits in §5 are provisional defaults until tested. At run time, if the runner cannot confirm that every configured limit (memory, CPU/wall clock, output, files, disk, no network) is in force, the run is refused with `infrastructure_error` and nothing executes.

## 10. Testing (once implemented)
Negative tests (acceptance criterion), each run against every available runner:
- **Filesystem escape:** reading `/etc/passwd`, `C:\Windows\win.ini`, the database path, `../` paths, an archive containing `../../evil` and symlinks; writing outside `/work`; overwriting the harness.
- **Network:** opening a socket to an external host, to `127.0.0.1:8000` (the app's own API) and to a cloud metadata address.
- **Resources:** infinite loop, recursion bomb, memory bomb, writing a 1 GB file, creating 100,000 small files, printing 100 MB to stdout, fork bomb and thread creation (Option B).
- **Process spawning:** `subprocess`, `os.system`, `os.fork`.
- **Result tampering:** a submission printing fake "OK" lines, writing to the results file location, exiting with status 0 after failing.
- **Secrets:** environment variables inside the run contain only the fixed set; a configured API key is not visible.
- **Cleanup:** no workspace remains after success, failure, timeout, cancellation and a simulated worker crash.
- **Reproducibility:** the same submission, runtime and specification give the same per-test outcomes.
- **Responsiveness:** `GET /api/health` answers quickly while a run is maxing out its limits.

## 11. Decisions
| # | Decision | Recommendation | Owner decision |
|---|---|---|---|
| X1 | First language (open question 1) | Python, standard library only. | **Accepted.** |
| X2 | Isolation technology on Windows (open question 2) | WebAssembly (Wasmtime + CPython for WASI) first, subject to the spike in §9. A hardened container runner (Docker/Podman on WSL 2, gVisor where available) later, as an optional extra for other languages. Windows Sandbox and plain subprocesses rejected. | **Accepted as a feasibility spike, not a commitment:** verify on the owner's Windows machine that the runtime works and enforces the required isolation and limits before choosing it. If it cannot, never fall back to ordinary host subprocess execution. |
| X3 | Local or remote (open question 3) | Local only for now. A remote sandbox only with explicit consent and a separate decision. | **Accepted.** |
| X4 | Runtime and dependency updates (open question 4) | Hash-pinned manifest changed through PRs; old runtimes kept for reproducibility; packages vendored at build time from a hashed lock file, never installed at run time. | **Accepted.** |
| X5 | Network access | Always off in the first release, with no setting to turn it on. | **Accepted.** |
| X6 | Default limits | 10 s wall clock, 256 MB memory, 64 KB output per stream, 200 files, 50 MB disk; global maxima in settings cap what assignments can request. | **Accepted as provisional defaults:** test them against the actual runtime, enforce hard limits, and fail closed if a limit cannot be enforced. |
| X7 | Role in grading | Evidence only; never a score by itself; the evaluation records which run it used. | **Accepted.** |
| X8 | Timing | Phase 5. Run the spike only when a course with programming assignments is chosen. | **Accepted.** |

Recorded as D-018. Only after a passing spike, implement: runner interface and fake runner → validation and workspace handling → Option A runner → negative test suite → `code_runs` and UI → grading integration.

## 12. Known limitations
- Option A cannot run code that needs threads, subprocesses, sockets or native extensions.
- No sandbox is perfect: a bug in Wasmtime or in a container runtime could allow an escape. The design keeps the host attack surface small and adds process separation and limits, but cannot rule this out.
- Tests show behaviour on the given cases only.
- Resource measurements differ between runners and are reported as approximate.

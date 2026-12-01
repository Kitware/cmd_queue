# AGENTS.md

This guide orients AI coding agents and developers working in this repository. It applies to the entire repo (no nested AGENTS files).

## Maintainer Design Policy (read before proposing or implementing fixes)

`cmd_queue` is a practical command execution tool, not a verification engine.
User experience, throughput, compatibility, and tolerance of imperfect environments
are first-class requirements, alongside correctness. Follow
[the development principles](docs/development-principles.md) when interpreting
reviews, audit findings, or implementation plans.

- Prefer making an operation work over introducing another reason to reject it.
  Quote or normalize inputs at the backend boundary rather than restricting
  otherwise useful inputs. Respect explicit dependencies and placement constraints.
- Keep execution best-effort: preserve independent jobs, partial results, detach
  behavior, and existing user-configured failure policies. Report known failures
  accurately using information already available; do not require proof of success.
- **Do not introduce additional runtime work or stricter/excess validation merely
  to improve correctness, confidence, or verifiability.** Additional runtime
  checks, queries, polling, retries, hashing, scans, bookkeeping, fail-fast
  policies, and new validation restrictions must be justified by a concrete user
  benefit **and explicitly requested by the maintainer (Jon Crall)** before they
  are implemented. An audit recommendation, general bug-fix request, or approval
  of unrelated work is not that request. Even when requested, keep the normal
  execution path free of unnecessary overhead and redundant checks.
- Human-readable generated Bash is a core product feature. Prefer simple,
  inspectable scripts over defensive scaffolding. The CLI's `submit ... --`
  interface is for ordinary program invocations with normal shell quoting,
  not deferred evaluation of arbitrary shell source. Document this boundary;
  do not add a parser, escaping conventions, or runtime checks to emulate Bash.
- Preserve existing safeguards and recovery fallbacks. The policy against new
  hardening is not authorization to remove protections already in place. Use
  explicit `else` branches where they clarify mutually exclusive paths.
- This does not prohibit ordinary bug fixes using existing information, correct
  shell argument construction, or honoring the existing contract. Be especially
  careful with destructive operations: do not guess which queue to terminate.
- If an improvement needs an unapproved tradeoff, document the proposal and its
  costs, defer it, and complete the rest of the requested work. Do not turn every
  hypothetical concern into a question, release blocker, new flag, or subsystem.

Historical audit plans in `docs/planning/` are a record of findings and candidate
repairs, not independent authorization to change these policies.

## Project Snapshot
- **Purpose:** `cmd_queue` builds and executes DAGs of shell commands via interchangeable backends (serial, tmux, slurm, experimental Airflow) with both Python and CLI frontends.
- **Entry points:** `cmd_queue/main.py` (and `python -m cmd_queue`) and the `cmd_queue` console script defined in `pyproject.toml`. Rich CLI scaffolding lives in `cmd_queue/cli_boilerplate.py`.
- **Backbone types:** queue abstractions in `cmd_queue/base_queue.py` with Bash job helpers in `serial_queue.py`, `tmux_queue.py`, and `slurm_queue.py`. The Airflow prototype is in `airflow_queue.py`.
- **Monitoring:** `monitor_app.py` provides textual/rich monitors; many utilities are under `cmd_queue/util/` (bash helpers, networkx graph formatting, tmux helpers, textual extensions, YAML helpers).
- **Examples & docs:** Examples live in `examples/`. Sphinx sources are under `docs/` with `docs/source/index.rst` as the landing page.

## Repository Layout
- `cmd_queue/`: core package
  - `__init__.py`: usage-rich module docstring, backend demos, convenience imports.
  - `__main__.py`: wiring for the CLI entry point.
  - `base_queue.py`: core queue classes and shared behaviors.
  - `serial_queue.py`: always-available backend producing sequential bash scripts.
  - `tmux_queue.py`: tmux workers with GPU pinning support; requires system `tmux`.
  - `slurm_queue.py` / `slurmify.py`: slurm submission logic and sbatch templating.
  - `airflow_queue.py`: experimental Airflow DAG generator.
  - `monitor_app.py`: runtime monitoring UI (rich/textual-driven).
  - `util/`: shared helpers (`util_bash.py`, `util_networkx.py`, `util_tmux.py`, `util_network_text.py`, `util_yaml.py`, `richer.py`, etc.).
  - `py.typed` is included; prefer typed Python source and internal dataclasses/protocols for new code.
- `tests/`: pytest suites covering CLI flows, bash job error handling, import sanity, and tmux queue error handling (skips when tmux unavailable).
- `docs/`: Sphinx configuration (`Makefile`, `source/conf.py`, `source/index.rst`, manual notes in `source/manual/pitch.rst`).
- `examples/`: sample queue definitions.
- Tooling scripts in repo root: `run_developer_setup.sh`, `run_tests.py`, `run_linter.sh`, `run_doctests.sh`, `run_developer_setup.sh`, `publish.sh`, plus packaging metadata (`setup.py`, `pyproject.toml`, `MANIFEST.in`).
- `dev/`: helper scripts/keys for internal CI (generally not needed for day-to-day development).

## Environment Setup
- Requires Python **>=3.10** (per `setup.py` / `pyproject.toml` metadata). Create and activate a virtual environment before installing.
- Quick setup (installs dependencies and editable package):
  ```bash
  ./run_developer_setup.sh
  ```
- Dependency groups:
  - Core runtime: see `requirements/runtime.txt` (ubelt, networkx, rich, pandas, ruamel.yaml, psutil, numpy versions keyed to Python versions).
  - Testing: `requirements/tests.txt` (pytest, xdoctest, pytest-cov, coverage).
  - Linting/docs/optional extras are in `requirements/linting.txt`, `requirements/docs.txt`, and `requirements/optional.txt`.
- Backend system dependencies:
  - **tmux backend** requires `tmux` available on PATH.
  - **slurm backend** needs an active Slurm deployment (sbatch/squeue, etc.).
  - **Airflow backend** is experimental and assumes an existing Airflow environment.

## Running & Writing Tests
- Full suite (pytest + coverage + xdoctest):
  ```bash
  python run_tests.py
  ```
  Outputs coverage HTML to `htmlcov/`.
- Targeted runs:
  ```bash
  pytest tests             # test modules
  pytest cmd_queue         # package-level xdoctests and unit tests
  ./run_doctests.sh        # xdoctest all cmd_queue modules
  ```
- CLI linting:
  ```bash
  ./run_linter.sh          # flake8 on cmd_queue and tests
  ```
- Notes:
  - Tmux-dependent tests skip automatically when `tmux` is missing.
  - `pyproject.toml` configures pytest options, doctest style, and coverage ignore rules.
  - Prefer adding doctested examples to module/function docstrings; they are executed via xdoctest.

## Documentation
- Build Sphinx docs locally:
  ```bash
  make -C docs html
  ```
- Sources are in `docs/source/` with autogenerated API docs under `docs/source/auto/` and narrative guides under `docs/source/manual/`.
- README.rst provides a user-facing overview and quickstart examples; keep it aligned with code changes.

## Working with the CLI
- The `cmd_queue` CLI stores queue JSON definitions under `~/.cache/cmd_queue/cli` by default (override with `--dpath`).
- Common commands (see `CmdQueueCLI` in `cmd_queue/main.py`): `new`, `submit`, `show`, `run`, `cleanup`. `cleanup` kills tmux sessions prefixed with `cmdq_`.
- Use `--backend` to select `serial`, `tmux`, or `slurm`. The Airflow backend emits a DAG scaffold but is not fully supported.

## Extending / Refactoring Tips
- Backwards compatibility is a first-class constraint. Preserve historical imports from `cmd_queue.serial_queue`, `cmd_queue.tmux_queue`, `cmd_queue.slurm_queue`, and `cmd_queue.airflow_queue` even if backend internals move elsewhere.
- Prefer additive APIs and private helpers before public API changes. Use `ub.schedule_deprecation` for behavior changes that users may observe.
- Queue/backends: keep `Queue.create`, `Queue.available_backends`, `Queue.submit`, `Queue.sync`, `finalize_text`, `print_commands`, `run`, and `read_state` behavior stable unless a change is deliberate and covered by compatibility tests.
- Internal shared logic belongs in private modules such as `_registry.py`, `_graph.py`, `_rendering.py`, and `_types.py`; the historical modules should remain valid user import paths.
- Jobs: `serial_queue.BashJob` encapsulates command strings, logging, and dependency wiring; reuse its helpers when adding new behaviors.
- Utilities: prefer existing helpers in `cmd_queue/util/` for bash quoting, graph formatting, tmux control, and YAML serialization instead of reimplementing.
- Monitoring: `monitor_app.py` integrates rich/textual views; ensure new backend events surface there for consistent UX.
- Keep CLI and Python APIs aligned—update both docstrings and CLI boilerplate when changing flags or outputs.

## Release & Packaging Notes
- Console script is defined in `pyproject.toml` under `[tool.xcookie.entry_points]` (`cmd_queue = cmd_queue.__main__:main`).
- Package metadata lives in `setup.py`, `pyproject.toml`, and `MANIFEST.in`; update versioning and classifiers there when publishing.
- Continuous integration references helper scripts in the repository root; preserve compatibility when altering developer workflow commands.

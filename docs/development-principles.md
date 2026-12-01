# Development principles: practical execution, UX, and performance

This is the maintainer's standing guidance for `cmd_queue` development, including
AI-assisted reviews and implementation. It applies across the Python API, CLI,
backends, monitoring, and tooling. Read it together with `AGENTS.md`.

## 1. Correctness serves the user

The purpose of the library is to make running shell commands convenient and
reliable, including on heterogeneous machines and HPC installations. Correctness
matters because it enables useful computation. It is not a reason to maximize
validation, confidence, or verifiability at the expense of usability.

- Prefer a repair that accepts and correctly handles the user's input over a
  repair that rejects the input. Use proper quoting, normalization, collision
  handling, and existing backend capabilities rather than unnecessarily narrow
  global input restrictions. A label is not necessarily a shell token, filename,
  or session identifier.
- Separate execution, monitoring, and reporting. A failed job does not generally
  mean that unrelated jobs should stop. A missing optional monitor should not
  prevent execution. A user who detaches should not have to wait for completion.
- Use known results accurately. Do not invent a successful outcome for a known
  failure or rejected submission. Conversely, lack of positive confirmation is
  not itself a failure. Preserve existing best-effort behavior where outcome
  information is unavailable; do not require a more capable environment solely
  to establish certainty.
- Preserve working APIs, defaults, and practical escape hatches. Do not add new
  errors, exceptions, or requirements solely because a configuration cannot be
  proven correct. Respect explicit user constraints, existing failure policies,
  and actual dependencies.
- Be conservative about destructive actions. Avoid terminating unrelated work or
  guessing ownership. Use identity and information already available; preserve
  explicit user-directed cleanup and recovery paths.

## 2. Additional validation and runtime work require explicit approval

A potential improvement may be worth implementing eventually. It is not a
permanent prohibition. However, **a new runtime cost or additional validation
beyond what is necessary to perform the requested operation must have both a
concrete justification and an explicit request from the maintainer (Jon Crall).**
A theoretical correctness benefit, audit severity label, LLM recommendation,
passing test, or broad request to fix bugs does not constitute that request.

Examples of changes subject to this rule:

- Extra subprocesses, scheduler/accounting queries, filesystem or manifest
  scans, graph traversals, hashes, synchronous I/O, locks, and persistent
  bookkeeping, including costs that are small per job but large per queue.
- New polling, retries, preflight probes, timeouts, and post-run verification,
  including mandatory checks intended to confirm that an existing operation
  succeeded.
- Stricter name or argument validation, new required metadata or environment
  capabilities, fail-fast defaults, and treating unknown outcomes as errors.
- Optional strictness modes or diagnostic subsystems proposed solely to improve
  verification. Being opt-in does not authorize implementing a new feature.

This does not require permission for every ordinary instruction in a bug fix.
Use existing state, results, and lookups to implement the actual operation
correctly; properly quote literal data, preserve explicit dependency semantics,
fix incorrect indexing, or avoid an unintended destructive action. Prefer a
replacement or reuse of work already being performed to a second independent
check. A repair that needs additional runtime checking or other overhead beyond the
existing operation, or a more restrictive contract, must still be explicitly
requested. Do not waive this requirement because the added cost seems small.

When proposing such a change, state the concrete user problem, a reproducible
failure or evidence where practical, why reuse or a cheaper repair is inadequate,
expected cost and scaling (per submission, job, worker, rank, or monitor tick),
compatibility implications, and how existing workflows will remain usable.
Measure where runtime cost could be material; do not invent performance claims.
If explicitly requested, design the feature to avoid unnecessary cost on the
normal path: reuse existing information, batch work, perform it lazily, or use
an explicitly selected mode where appropriate. A request is not a license for
unrelated validation or further scope expansion.

If approval has not been given, record the proposal as deferred with its
tradeoffs and continue the remaining authorized work. Do not ask the maintainer
to approve every speculative enhancement or pause an otherwise completable task.

## 3. Preserve the cost model

A queue can contain many thousands of short jobs. Scheduler requests, subprocess
startup, Python object allocation, filesystem I/O, and monitor refresh work can
dominate useful computation when repeated at scale. Generated shell scripts
should stay lightweight. Monitoring must not become a second execution engine.

- Avoid per-job subprocesses or filesystem probes when an existing batched
  result or in-memory lookup can supply the information. Do not add polling to
  establish properties of jobs that already report their state.
- Do not make accounting, extra services, persistent registration, or stronger
  environment assumptions mandatory for ordinary use. Preserve fallback behavior.
- Avoid changing the unnamed/default path to support an explicitly selected
  feature. Keep feature-specific work on the feature's path.
- Do not add a subsystem, abstraction, public setting, or dependency when a
  local repair is sufficient. Prefer simple code that can be understood by
  static reading. Reuse existing helpers where useful.

## 4. Transparent scripts and ordinary CLI invocations

Generated Bash is part of the user interface. Users should be able to read,
inspect, copy, modify, and execute it themselves. LLM assistance does not remove
this requirement. Keep operational boilerplate proportional to the functionality
it provides; do not accumulate defensive conditionals and status checks simply
because an agent can generate or explain them. Prefer readability and reuse of
existing mechanisms. A broader restructuring of existing bookkeeping should be
considered separately, not smuggled into a bug fix.

The primary CLI use case is queuing a set of well-defined program invocations.
A command should be copyable after `submit QUEUE --` with the same shell quoting
as the original invocation. This interface receives argv from the submitting
shell, not arbitrary unprocessed Bash source. Expansions and operators handled
by the submitting shell cannot be recovered or deferred automatically. Document
that boundary rather than adding special escaping, another parser, or validation
of arbitrary shell expressions. Preserve the existing explicit shell-command
forms for callers who intentionally need them.

## 5. Examples of the intended tradeoffs

| Situation | Prefer | Avoid without explicit request |
|---|---|---|
| Backend already returns a result | Consume that result | Re-polling to prove it independently |
| Slurm rejects a submission | Report the known failure, preserve independent work | Blanket fail-fast or mandatory accounting retries |
| Slurm cannot recover a completed job's status | Existing best-effort fallback | A mandatory proof of completion or error on uncertainty |
| A logical name contains a backend-specific special character | Quote or map it safely at that boundary | A library-wide restrictive name regex |
| Optional monitor cannot start | Fall back to inline monitoring | Failing or killing already-launched work |
| Named workers need sensible ordering | Respect dependencies and improve ordering on the named path | Extra edges, global scheduling changes, or rejecting feasible inputs |
| Queue cleanup could target unrelated work | Use existing exact identity; skip ambiguous automatic targets | Guessing ownership or mandatory scans/registration |
| A worker fails to launch | Report partial launch and preserve work already started | Unconditional `set -e` or repeated probes of every worker |

These are examples of decision-making, not instructions to implement every
feature in the table. Existing code and explicit maintainer requests determine
implementation scope.

## 6. Verification and review

Development-time tests are valuable and do not need to become production
runtime checks. Use focused regression tests for observable bugs, compatibility,
permissive behavior, and degraded environments. Prefer tests that exercise
realistic operations over redundant assertions, exhaustive input rejection, or
testing internal implementation details solely to maximize coverage.

Run existing relevant tests and report actual limitations (e.g., a Slurm
cluster is not available). Do not create universal release gates that require
unavailable external infrastructure. Assess an identified bug separately from
its proposed remedy: finding a defect is not authorization for an expensive,
strict, or architecture-changing solution. Release blockers should be tied to
concrete material user impact, not the absence of an ideal guarantee.

## 7. Relationship to planning documents

The July 2026 audit under `docs/planning/` remains useful evidence and a source
of candidate improvements. Its historical implementation prescriptions, including
broad name validation, extra polling and universal verification gates, are
subject to this policy. They do not override the maintainer's explicit approval
requirement. Keep the findings; reconsider the proposed repairs against current
code, current scope, UX, compatibility, and the cost model.

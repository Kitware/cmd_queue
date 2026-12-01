# 0.3.3 release stabilization

Review baseline: main `5ed812d87c52c615907318df3ad438275a6d89fc`,
PR snapshot `5bed80bbfd85cbe009f05d45d7ed15979b3499f4`, December 1, 2026.

This document records the revised review recommendations, not completed work
or authorization for additional runtime costs, restrictions, or new policies.
Follow the [development principles](../development-principles.md). Verify each
finding against the current code before changing it; do not reimplement repairs
that have landed in the meantime. Prefer local repairs and continue with the
unblocked items if a proposal requires additional maintainer approval.

## Focused stabilization work

1. **CLI results.** Consume an aggregate state returned by `queue.run()` where
   available, falling back to existing state-reading behavior where necessary.
   Exit nonzero for known job failures, including rejected submissions. Distinguish
   actual empty queues using existing queue information rather than treating a
   missing aggregate as an empty queue. Preserve detach/nonblocking behavior and
   best-effort success when no failure is known. Do not add polling or make Python
   `run()` raise merely because a job failed. Cover both CLI entry points and the
   existing backend return conventions.
2. **Rejected Slurm submissions.** Include existing `not-submitted` statuses in
   the failure aggregate. Keep monitoring successfully submitted jobs and preserve
   the configured failure policy; avoid a blanket submission abort. Do not add
   accounting queries, mandatory retries, or new unknown-outcome policies.
3. **Named workers.** Improve submission-order behavior within a rank subject to
   dependencies; do not change unnamed scheduling or add dependency edges.
   Prefer existing ordering information and reuse existing sorting work. A
   priority-based topological sort is a candidate, not a mandate to add scheduling
   overhead. For naming, replace dots with underscores to match tmux. Users
   should choose distinct names after normalization; do not add collision checks
   or an encoding scheme for this. Existing rank/placement limitations can be
   explained rather than requiring a scheduler redesign.
4. **Scoped cleanup.** Fix overlapping-name ambiguity in both CLI and automatic
   tmux cleanup. Use exact ownership information where already available and
   retain compatible recognition of unambiguous legacy sessions. Leave ambiguous
   sessions alone during scoped automatic cleanup. Use existing Slurm job IDs
   rather than names for scoped cancellation where possible. Do not add per-session
   queries, persistent registries, or directory scans. If existing information is
   insufficient, propose the smallest identity representation with its cost before
   adding metadata writes or other runtime work.
5. **Graceful monitoring and launch errors.** If optional hybrid side-monitor
   creation fails, fall back to inline monitoring. Fix help controls using the
   existing event handling. Preserve the simple tmux driver and existing checked
   execution behavior. Defer improving detection of partial launch failures;
   do not add per-worker defensive conditionals, blanket `set -e`, recovery
   machinery, or additional probes to this release.
6. **Compatibility and usability.** Preserve `BashJob` positional arguments when
   adding `worker`; scope `_COMMAND_TAIL` to a CLI invocation. Keep the existing
   parser and command-tail reconstruction. Document that `submit ... --` queues
   ordinary program invocations without extra escaping, not arbitrary deferred
   shell source. Improve outdated usage examples and refresh the dependency
   lockfile where feasible. Defer changes to the alternative parser syntax
   unless a concrete user-facing need is established.

## Verification appropriate to this release

Use the existing test suite and focused behavioral regression tests: known
failures reported accurately, independent work preserved, unavailable accounting
or monitor functionality handled gracefully, named-worker ordering and naming,
non-overlapping cleanup, CLI quoting, and Python API compatibility. Include a
normal queue without named workers to guard its unchanged behavior. Run a real
tmux smoke test and Slurm smoke test when the environment supports them. Report
what was and was not tested; lack of a local Slurm cluster is not by itself a
reason to impose new runtime verification or a universal release gate.

## Deferred proposals, not permanent prohibitions

Mandatory accounting/retries, strict outcome policies, extra session probes,
worker recovery/rescheduling, persistent named-worker scheduling, a unified
backend result protocol, centralized Slurm monitoring, and new metadata or
validation infrastructure are not part of this stabilization scope. Some may
become valuable in the future. Any additional runtime work or extra validation
needs a demonstrated user benefit, a low-cost implementation strategy, and an
explicit maintainer request. Do not implement these merely because a review
mentioned them. Prefer removing existing scheduler traffic before adding more.

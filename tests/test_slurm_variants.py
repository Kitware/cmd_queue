# test_slurm_preamble_insertion.py
import shlex

from cmd_queue.slurm_queue import SlurmJob, SlurmQueue


def _extract_wrap_payload(sbatch_args):
    """
    Given the list returned by SlurmJob._build_sbatch_args(...),
    extract the string passed to --wrap and unquote it.
    """
    # sbatch_args contains an entry like: '--wrap \'<payload>\''
    wrap_items = [item for item in sbatch_args if item.startswith('--wrap ')]
    assert len(wrap_items) == 1, (
        f'Expected exactly one --wrap item, got: {wrap_items}'
    )
    wrap_item = wrap_items[0]

    # split once: "--wrap <quoted payload>"
    _, quoted_payload = wrap_item.split(' ', 1)

    # The payload is shlex.quote(...)'d in the implementation
    payload = shlex.split(quoted_payload)[0]
    return payload


def test_slurm_availability_tolerates_a_disappearing_process(monkeypatch):
    import os

    import psutil
    import ubelt as ub

    def vanished(process):
        raise psutil.NoSuchProcess(process.pid)

    monkeypatch.setattr(ub, 'find_exe', lambda name: '/bin/squeue')
    monkeypatch.setattr(psutil, 'pids', lambda: [os.getpid()])
    monkeypatch.setattr(psutil.Process, 'name', vanished)

    assert not SlurmQueue.is_available()


def test_slurm_wrap_contains_global_then_job_preamble_then_command():
    # Global preamble: specified on the queue
    global_preamble = ['echo GLOBAL1', 'echo GLOBAL2']

    # Job preamble: specified per submit
    job_preamble = 'echo JOB1'

    command = 'echo RUN'

    queue = SlurmQueue(preamble=global_preamble)

    job = queue.submit(command, preamble=job_preamble)
    assert isinstance(job, SlurmJob)

    # Directly build sbatch args the same way SlurmQueue does
    sbatch_args = job._build_sbatch_args(global_preamble=queue.header_commands)
    print(f'sbatch_args={sbatch_args}')

    payload = _extract_wrap_payload(sbatch_args)

    # The payload should be a single shell line with && joining
    expected = ' && '.join(global_preamble + [job_preamble, command])

    # Exact match is reasonable here because payload construction is deterministic
    assert payload == expected, f'\nExpected:\n{expected}\nGot:\n{payload}'


def test_slurm_wrap_omits_missing_preambles():
    # No global preamble, no job preamble
    queue = SlurmQueue(preamble=None)
    job = queue.submit('echo ONLYCMD', preamble=None)

    sbatch_args = job._build_sbatch_args(global_preamble=queue.header_commands)
    payload = _extract_wrap_payload(sbatch_args)
    assert payload == 'echo ONLYCMD'

    # Global preamble only
    queue = SlurmQueue(preamble=['echo GLOBAL'])
    job = queue.submit('echo CMD', preamble=None)
    sbatch_args = job._build_sbatch_args(global_preamble=queue.header_commands)
    payload = _extract_wrap_payload(sbatch_args)
    assert payload == 'echo GLOBAL && echo CMD'

    # Job preamble only
    queue = SlurmQueue(preamble=None)
    job = queue.submit('echo CMD', preamble='echo JOB')
    sbatch_args = job._build_sbatch_args(global_preamble=queue.header_commands)
    payload = _extract_wrap_payload(sbatch_args)
    assert payload == 'echo JOB && echo CMD'


def test_slurm_setup_folds_into_preamble_gate():
    # ``setup`` is a gating precondition: it is folded into the preamble so the
    # ``&&`` chain short-circuits the command if setup fails. With no teardown
    # the command is not wrapped.
    queue = SlurmQueue(preamble=None)
    job = queue.submit('echo CMD', setup='acquire_lease')
    sbatch_args = job._build_sbatch_args(global_preamble=queue.header_commands)
    payload = _extract_wrap_payload(sbatch_args)
    assert payload == 'acquire_lease && echo CMD'

    # setup composes after an existing preamble (global then job then setup)
    queue = SlurmQueue(preamble=['echo GLOBAL'])
    job = queue.submit('echo CMD', preamble='echo JOB', setup='acquire_lease')
    sbatch_args = job._build_sbatch_args(global_preamble=queue.header_commands)
    payload = _extract_wrap_payload(sbatch_args)
    assert payload == 'echo GLOBAL && echo JOB && acquire_lease && echo CMD'


def test_slurm_teardown_wraps_command_with_trap():
    # ``teardown`` co-locates a signal-safe cleanup trap with the command. slurm
    # runs one process per job, so the trap lives directly in ``--wrap``.
    queue = SlurmQueue(preamble=None)
    job = queue.submit('echo CMD', teardown='release_lease')
    sbatch_args = job._build_sbatch_args(global_preamble=queue.header_commands)
    payload = _extract_wrap_payload(sbatch_args)

    # The command is wrapped in a brace group that installs the trap.
    assert '__cmdq_teardown() { release_lease ; }' in payload
    assert 'trap __cmdq_teardown EXIT' in payload
    assert "trap 'exit 143' TERM" in payload
    assert "trap 'exit 130' INT" in payload
    # The actual command runs inside the trapped group.
    assert 'echo CMD' in payload


def test_slurm_setup_gates_teardown():
    # ``setup && { trap...; command; }``: when setup fails the whole group
    # (which installs the trap) never runs, so nothing is torn down.
    queue = SlurmQueue(preamble=None)
    job = queue.submit(
        'echo CMD', setup='acquire_lease', teardown='release_lease'
    )
    sbatch_args = job._build_sbatch_args(global_preamble=queue.header_commands)
    payload = _extract_wrap_payload(sbatch_args)

    # setup precedes the trapped group via ``&&`` so it gates teardown.
    assert payload.startswith('acquire_lease && {')
    assert 'trap __cmdq_teardown EXIT' in payload


def test_slurm_teardown_executes_as_documented():
    # Execute the rendered wrap payload to confirm the runtime contract:
    # the command's exit code stays authoritative and teardown always runs.
    import subprocess

    queue = SlurmQueue(preamble=None)

    # command fails -> exit code preserved, teardown still runs
    job = queue.submit(
        'echo CMD; exit 5', name='a', setup='echo SETUP', teardown='echo TD'
    )
    payload = _extract_wrap_payload(
        job._build_sbatch_args(global_preamble=queue.header_commands)
    )
    r = subprocess.run(['bash', '-c', payload], capture_output=True, text=True)
    assert r.returncode == 5, 'command exit code stays authoritative'
    assert 'TD' in r.stdout, 'teardown runs even when command fails'

    # teardown fails -> does not flip a passing command
    job = queue.submit(
        'echo CMD', name='b', setup='echo SETUP', teardown='echo TD; false'
    )
    payload = _extract_wrap_payload(
        job._build_sbatch_args(global_preamble=queue.header_commands)
    )
    r = subprocess.run(['bash', '-c', payload], capture_output=True, text=True)
    assert r.returncode == 0, 'teardown failure must not flip the result'
    assert 'TD' in r.stdout

    # setup fails -> command skipped, teardown not run
    job = queue.submit('echo CMD', name='c', setup='false', teardown='echo TD')
    payload = _extract_wrap_payload(
        job._build_sbatch_args(global_preamble=queue.header_commands)
    )
    r = subprocess.run(['bash', '-c', payload], capture_output=True, text=True)
    assert r.returncode != 0, 'setup failure fails the job'
    assert 'CMD' not in r.stdout, 'command should not run if setup fails'
    assert 'TD' not in r.stdout, 'teardown should not run if setup fails'


def test_parse_scontrol_output_tolerates_bare_tokens():
    """scontrol output varies across slurm versions: a value with a space for a
    key not in special_keys (or an empty/bare token) must not crash the parser.
    Regression for `ValueError: not enough values to unpack` on aiq-gpu.
    """
    from cmd_queue.backends.slurm import parse_scontrol_output

    sample = '\n'.join(
        [
            'JobId=123 JobState=COMPLETED ExitCode=0:0',
            'JobName=smol_135_01_abc',
            'Reason=Memory Required Not Available BareToken',  # space value, unknown key
            'TRES=cpu=4,mem=16G,gres/gpu=2',
        ]
    )
    info = parse_scontrol_output(sample)
    assert info['JobState'] == 'COMPLETED'
    assert info['ExitCode'] == '0:0'
    assert info['JobName'] == 'smol_135_01_abc'


def test_sacct_job_state_is_best_effort():
    """_sacct_job_state never raises; returns '' for an unknown/bogus job id."""
    from cmd_queue.backends.slurm import _sacct_job_state

    assert _sacct_job_state('not-a-real-jobid-zzz') == ''


def test_parse_scontrol_missing_jobstate():
    """A purged/invalid job yields no JobState -> the monitor must use .get()."""
    from cmd_queue.backends.slurm import parse_scontrol_output

    assert parse_scontrol_output('').get('JobState') is None
    assert (
        parse_scontrol_output(
            'slurm_load_jobs error: Invalid job id specified'
        ).get('JobState')
        is None
    )


def test_sbatch_boolean_flags_render_cleanly():
    """Regression: boolean sbatch flags rendered as `--hold"` (stray trailing
    double-quote, f'--{key}"') — a malformed sbatch line that errors on submit
    or quote-pairs with a later argument."""
    queue = SlurmQueue(preamble=None)
    job = queue.submit('echo CMD', hold=True, requeue=True)
    sbatch_args = job._build_sbatch_args(global_preamble=queue.header_commands)
    assert '--hold' in sbatch_args
    assert '--requeue' in sbatch_args
    assert not any(
        '"' in a and not a.startswith(('--wrap', '--job-name', '--output'))
        for a in sbatch_args
        if a in ('--hold"', '--requeue"')
    ), sbatch_args
    assert '--hold"' not in sbatch_args and '--requeue"' not in sbatch_args


def test_a_failed_sbatch_still_leaves_readable_jobids():
    """
    sbatch that refuses a job (an unsatisfiable --gres, say) sets no variable.
    Writing `$VAR` bare produced `"JOB_052": ,` -- a jobids file that could not
    be parsed at all, so one rejected job took the monitor down for the whole
    queue with a JSONDecodeError at a character offset.
    """
    import json
    import subprocess

    from cmd_queue.backends.slurm import SlurmQueue

    queue = SlurmQueue(name='jobid-json')
    queue.submit('true', name='a')
    queue.submit('true', name='b')
    text = queue.finalize_text()
    assert ':-null}' in text, 'the dump must default an unset job id'

    # Run just the dump line with one variable set and one not, the way a
    # half-refused submission leaves the shell.
    dump = [line for line in text.splitlines() if '.jobids.json' in line]
    assert dump, 'the queue should write a jobids file'
    assert queue.jobid_fpath is not None
    queue.jobid_fpath.parent.mkdir(parents=True, exist_ok=True)
    script = 'JOB_000=12345\n' + '\n'.join(
        line
        for line in text.splitlines()
        if 'printf' in line or ':-null}' in line or '.jobids.json' in line
    )
    subprocess.run(['bash', '-c', script], check=True)
    written = json.loads(queue.jobid_fpath.read_text())
    assert written['JOB_000'] == 12345
    assert written['JOB_001'] is None, 'an unsubmitted job reads as null'

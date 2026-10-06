"""Exercise cancellation through the monitor, without a live scheduler."""

import json
import shlex

import pytest
import ubelt as ub

from cmd_queue.backends.slurm import SlurmQueue


class _CommandResult(dict):
    def __init__(self, stdout='', ret=0):
        super().__init__(out=stdout, ret=ret)
        self.stdout = stdout
        self.returncode = ret


def _queue(tmp_path, *names):
    queue = SlurmQueue(name='cancel-test')
    for name in names:
        queue.submit('true', name=name)
    queue.jobid_fpath = ub.Path(tmp_path / 'jobids.json')
    queue.jobid_fpath.write_text(json.dumps({
        f'JOB_{i:03d}': i + 100 for i in range(len(names))
    }))
    return queue


_HEADER = 'JOBID PARTITION NAME USER ST TIME NODES NODELIST(REASON)\n'


@pytest.mark.parametrize('initial_state', ['RUNNING', 'PENDING'])
@pytest.mark.parametrize('accounting', [False, True])
@pytest.mark.parametrize('cancelled', [
    'CANCELLED', 'CANCELLED by 1000', 'CANCELLED+',
])
def test_cancelled_job_fails(
    tmp_path, monkeypatch, capsys, initial_state, accounting, cancelled,
):
    queue = _queue(tmp_path, 'stopped')
    polls = 0

    def command(cmd):
        nonlocal polls
        if cmd.startswith('squeue '):
            polls += 1
            return _CommandResult(_HEADER)
        if cmd.startswith('scontrol show job '):
            if polls == 1:
                state = initial_state
            elif accounting:
                return _CommandResult('', ret=1)
            else:
                state = cancelled
            return _CommandResult(
                f'JobId=100 JobState={state} ExitCode=0:15\n'
                'JobName=stopped\nReason=None\nStdOut=/tmp/stopped.log\n'
                'StdErr=/tmp/stopped.log\n'
            )
        if cmd.startswith('sacct '):
            return _CommandResult(f'{cancelled}|\n')
        raise AssertionError(cmd)

    monkeypatch.setattr(ub, 'cmd', command)
    monkeypatch.setattr('time.sleep', lambda _: None)
    killed = []
    monkeypatch.setattr(queue, 'kill', lambda: killed.append(True))
    result = queue.monitor(headless=True, onfail='kill')
    assert result == {'passed': 0, 'failed': 1, 'skipped': 0, 'total': 1}
    assert killed == [True]
    output = capsys.readouterr().out
    assert 'Failed job (CANCELLED' in output
    assert 'Skip job' not in output
    if not accounting:
        assert '/tmp/stopped.log' in output


@pytest.mark.parametrize('accounting', [False, True])
def test_monitor_dependency_cleanup_stays_skipped(
    tmp_path, monkeypatch, capsys, accounting,
):
    queue = _queue(tmp_path, 'parent', 'dependent')
    cancellations = []

    def command(cmd):
        if cmd.startswith('squeue '):
            return _CommandResult(
                _HEADER + '101 debug dependent user PD 0:00 1 '
                '(DependencyNeverSatisfied)\n'
            )
        if cmd.startswith('scancel '):
            cancellations.append(shlex.split(cmd)[1:])
            return _CommandResult()
        if cmd.startswith('scontrol show job '):
            job_id = shlex.split(cmd)[3]
            if accounting and job_id == '101':
                return _CommandResult('', ret=1)
            state = 'FAILED' if job_id == '100' else 'CANCELLED'
            return _CommandResult(
                f'JobId={job_id} JobState={state} Reason=None ExitCode=1:0\n'
            )
        if cmd.startswith('sacct '):
            return _CommandResult('CANCELLED by 1000|\n')
        raise AssertionError(cmd)

    monkeypatch.setattr(ub, 'cmd', command)
    result = queue.monitor(headless=True)
    assert cancellations == [['101']], 'cancel the exact blocked job id'
    assert result == {'passed': 0, 'failed': 1, 'skipped': 1, 'total': 2}
    output = capsys.readouterr().out
    assert 'Failed job (FAILED)' in output
    assert 'Skip job' in output


def test_cancelled_job_with_retained_dependency_reason_stays_skipped(
    tmp_path, monkeypatch,
):
    queue = _queue(tmp_path, 'dependent')

    def command(cmd):
        if cmd.startswith('squeue '):
            return _CommandResult(_HEADER)
        if cmd.startswith('scontrol show job '):
            return _CommandResult(
                'JobId=100 JobState=CANCELLED '
                'Reason=DependencyNeverSatisfied ExitCode=0:0\n'
            )
        raise AssertionError(cmd)

    monkeypatch.setattr(ub, 'cmd', command)
    assert queue.monitor(headless=True) == {
        'passed': 0, 'failed': 0, 'skipped': 1, 'total': 1,
    }


def test_rejected_dependency_cleanup_does_not_claim_cancellation(
    tmp_path, monkeypatch,
):
    queue = _queue(tmp_path, 'dependent')

    def command(cmd):
        if cmd.startswith('squeue '):
            return _CommandResult(
                _HEADER + '100 debug dependent user PD 0:00 1 '
                '(DependencyNeverSatisfied)\n'
            )
        if cmd.startswith('scancel '):
            return _CommandResult(ret=1)
        if cmd.startswith('scontrol show job '):
            # Another actor cancelled it; the monitor's scancel failed.
            return _CommandResult('JobState=CANCELLED Reason=None\n')
        raise AssertionError(cmd)

    monkeypatch.setattr(ub, 'cmd', command)
    assert queue.monitor(headless=True) == {
        'passed': 0, 'failed': 1, 'skipped': 0, 'total': 1,
    }

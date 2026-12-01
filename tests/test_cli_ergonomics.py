"""
The CLI's behaviour when it is used wrong, and when it is used in a loop.

These are the mistakes a person actually makes at a prompt -- submitting to a
queue that does not exist, reusing a job name, depending on a job that was
never submitted -- and each one should produce a line that says what to do,
not a traceback and not a failure deferred to `run`.
"""

from __future__ import annotations

import ubelt as ub


def _cli(*args, **kwargs):
    """Run the CLI in a private queue directory.

    ``--dpath`` has to go before any ``--``: everything after that separator
    is the job, which is the whole point of the separator.
    """
    dpath = kwargs.pop('dpath')
    args = list(args)
    cut = args.index('--') if '--' in args else len(args)
    parts = args[:cut] + [f'--dpath={dpath}'] + args[cut:]
    return ub.cmd(['cmd_queue'] + parts, **kwargs)


def _dpath(name):
    return ub.Path.appdir(f'cmd_queue/tests/{name}').delete().ensuredir()


def test_submitting_to_a_queue_that_does_not_exist_says_how_to_make_one():
    dpath = _dpath('ergo_missing')
    info = _cli('submit', 'ghost', '--', 'true', dpath=dpath)
    assert info.returncode == 2
    assert 'no queue named' in info.stderr
    assert 'cmd_queue new ghost' in info.stderr


def test_a_duplicate_job_name_is_refused_at_submit_time():
    dpath = _dpath('ergo_duplicate')
    _cli('new', 'q', dpath=dpath).check_returncode()
    _cli('submit', 'q', '--jobname', 'a', '--', 'true', dpath=dpath)
    info = _cli('submit', 'q', '--jobname', 'a', '--', 'true', dpath=dpath)
    assert info.returncode == 2
    assert 'already has a job named' in info.stderr
    # and the rejected submit must not claim to have queued anything
    assert 'queued a' not in info.stdout


def test_depending_on_an_unsubmitted_job_is_refused_at_submit_time():
    dpath = _dpath('ergo_depends')
    _cli('new', 'q', dpath=dpath).check_returncode()
    _cli('submit', 'q', '--jobname', 'first', '--', 'true', dpath=dpath)
    info = _cli(
        'submit',
        'q',
        '--jobname',
        'second',
        '--depends=nope',
        '--',
        'true',
        dpath=dpath,
    )
    assert info.returncode == 2
    assert 'cannot depend on' in info.stderr
    assert 'first' in info.stderr, 'the message should name the known jobs'


def test_new_says_when_it_replaces_a_queue_that_had_jobs():
    dpath = _dpath('ergo_replace')
    _cli('new', 'q', dpath=dpath).check_returncode()
    _cli('submit', 'q', '--jobname', 'a', '--', 'true', dpath=dpath)
    info = _cli('new', 'q', dpath=dpath)
    info.check_returncode()
    assert 'replacing queue' in info.stdout and '1 job' in info.stdout


def test_list_reports_each_queue_and_its_job_count():
    dpath = _dpath('ergo_list')
    _cli('new', 'alpha', dpath=dpath).check_returncode()
    _cli('submit', 'alpha', '--', 'true', dpath=dpath)
    _cli('submit', 'alpha', '--', 'true', dpath=dpath)
    _cli('new', 'beta', dpath=dpath).check_returncode()
    info = _cli('list', dpath=dpath)
    info.check_returncode()
    lines = {
        line.split()[0]: line.split()[1]
        for line in info.stdout.strip().splitlines()[1:]
    }
    assert lines['alpha'] == '2'
    assert lines['beta'] == '0'


def test_the_default_output_is_the_work_not_the_config():
    """
    Every invocation used to dump the parsed config, which buried the output
    and (via ub.urepr -> numpy) cost more than the submit itself.
    """
    dpath = _dpath('ergo_quiet')
    _cli('new', 'q', dpath=dpath).check_returncode()
    info = _cli(
        'submit', 'q', '--jobname', 'a', '--', 'echo', 'hi', dpath=dpath
    )
    info.check_returncode()
    assert 'config = ' not in info.stdout
    assert info.stdout.strip() == 'queued a: echo hi'

    loud = _cli(
        'submit',
        'q',
        '--jobname',
        'b',
        '--verbose=2',
        '--',
        'true',
        dpath=dpath,
    )
    loud.check_returncode()
    assert 'config = ' in loud.stdout, '--verbose=2 still explains itself'

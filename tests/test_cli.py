def test_cli():
    """
    Ensure the CLI works as expected
    """

    import ubelt as ub

    dpath = ub.Path.appdir('cmd_queue/tests/tests_cli').ensuredir()

    bash_text = ub.codeblock(
        r"""
        set -e
        cmd_queue new testqueue1

        cmd_queue submit --jobname "job1" -- testqueue1 \
            python -c "print('hello world 1')"

        cmd_queue submit --jobname "job2" -- testqueue1 \
            python -c "print('hello world 2')"

        cmd_queue show testqueue1

        cmd_queue run testqueue1 --backend=serial
        """
    )

    fpath = dpath / 'test_script.sh'
    fpath.write_text(bash_text)

    info = ub.cmd('bash test_script.sh', cwd=dpath, verbose=3)
    info.check_returncode()


def test_cli_single_executable():
    """
    Test just the submit and show part of the bash workflow
    """

    import ubelt as ub

    dpath = ub.Path.appdir('cmd_queue/tests/tests_cli').ensuredir()

    true_exe = ub.find_exe('true')

    bash_text = ub.codeblock(
        rf"""
        set -e
        cmd_queue new testqueue2

        cmd_queue submit --jobname "job1" -- testqueue2 \
            true

        cmd_queue submit --jobname "job2" -- testqueue2 \
            {true_exe}

        cmd_queue show testqueue2

        cmd_queue run testqueue2 --backend=serial
        """
    )

    fpath = dpath / 'test_script.sh'
    fpath.write_text(bash_text)

    info = ub.cmd('bash test_script.sh', cwd=dpath, verbose=3)
    info.check_returncode()


def test_cli_command_is_reconstructed_as_typed():
    """
    Everything after a bare ``--`` is the job. It must reach the worker as the
    argv that was typed -- including bash operators inside a quoted argument,
    and arguments that look like this CLI's own options.
    """

    import ubelt as ub

    dpath = ub.Path.appdir('cmd_queue/tests/tests_cli_reconstruct').ensuredir()

    bash_text = ub.codeblock(
        r"""
        set -e
        cmd_queue new reconstruct_queue

        # A compound command, quoted, behind `bash -c`.
        cmd_queue submit reconstruct_queue --jobname compound -- \
            bash -c 'echo $((111 + 222)); echo $((111 + 333))'

        # A single quoted argument is a bash line, operators and all.
        cmd_queue submit reconstruct_queue --jobname operators -- \
            'echo $((7 * 6)) && echo $((8 * 8))'

        # The job's own flags are the job's, not ours: --workers belongs to
        # `cmd_queue run`, and must survive as an argument here.
        cmd_queue submit reconstruct_queue --jobname flags -- \
            python -c 'import sys; print("argv:", sys.argv[1:])' --workers 99

        cmd_queue run reconstruct_queue --backend=serial
        """
    )

    fpath = dpath / 'test_script.sh'
    fpath.write_text(bash_text)

    info = ub.cmd('bash test_script.sh', cwd=dpath, verbose=3)
    info.check_returncode()
    out = info.stdout
    # Assert on what the commands COMPUTE. The queue echoes every command it
    # builds, so asserting on text that appears in the command itself would
    # pass whether or not the job ever ran.
    assert isinstance(out, str)
    assert '333' in out and '444' in out, 'the compound command did not run'
    assert '42' in out and '64' in out, 'the quoted line lost its operators'
    assert "argv: ['--workers', '99']" in out, 'the job lost its own flags'


def test_cli_run_reports_failure_in_its_exit_code():
    """
    ``cmd_queue run`` returns 1 when a job in the queue failed, so a caller
    can check ``$?`` instead of parsing the monitor.
    """

    import ubelt as ub

    dpath = ub.Path.appdir('cmd_queue/tests/tests_cli_status').ensuredir()

    fpath = dpath / 'test_script.sh'
    fpath.write_text(
        ub.codeblock(
            r"""
            set -e
            cmd_queue new status_queue
            cmd_queue submit status_queue --jobname good -- bash -c 'exit 0'
            cmd_queue submit status_queue --jobname bad -- bash -c 'exit 3'
            cmd_queue run status_queue --backend=serial
            """
        )
    )
    info = ub.cmd('bash test_script.sh', cwd=dpath, verbose=3)
    assert info.returncode == 1, 'a failed queue must not report success'

    fpath.write_text(
        ub.codeblock(
            r"""
            set -e
            cmd_queue new clean_queue
            cmd_queue submit clean_queue --jobname good -- bash -c 'exit 0'
            cmd_queue run clean_queue --backend=serial
            """
        )
    )
    info = ub.cmd('bash test_script.sh', cwd=dpath, verbose=3)
    assert info.returncode == 0


def test_cli_worker_names_the_tmux_session():
    """
    ``--worker`` puts a job in a tmux session named for it, so `C-b s` lists
    work by name instead of by worker index.
    """

    import ubelt as ub

    dpath = ub.Path.appdir('cmd_queue/tests/tests_cli_worker').ensuredir()

    fpath = dpath / 'test_script.sh'
    fpath.write_text(
        ub.codeblock(
            r"""
            set -e
            cmd_queue new worker_queue
            cmd_queue submit worker_queue --jobname sri --worker sri -- true
            cmd_queue submit worker_queue --jobname umd --worker umd -- true
            cmd_queue submit worker_queue --jobname anon -- true
            cmd_queue show worker_queue --backend=tmux --workers=1
            """
        )
    )
    info = ub.cmd('bash test_script.sh', cwd=dpath, verbose=3)
    info.check_returncode()
    out = info.stdout
    assert isinstance(out, str)
    assert 'cmdq_worker_queue_sri' in out
    assert 'cmdq_worker_queue_umd' in out
    # the unnamed job keeps a numbered worker
    assert 'cmdq_worker_queue_000' in out


def test_cli_command_tail_scope(tmp_path):
    import json

    from cmd_queue.main import CmdQueueCLI, main

    dpath = f'--dpath={tmp_path}'
    main(['new', 'q', dpath])
    main(['submit', 'q', dpath, '--', 'echo', 'first'])
    CmdQueueCLI.submit.main(
        argv=0, qname='q', dpath=str(tmp_path), command=['echo', 'third']
    )
    rows = json.loads((tmp_path / 'q.cmd_queue.json').read_text())
    from cmd_queue.main import _reconstruct_bash

    assert [
        _reconstruct_bash(row['command'])
        for row in rows
        if row['type'] == 'command'
    ] == [
        'echo first',
        'echo third',
    ]


def test_cli_consumes_known_backend_result(monkeypatch, capsys, tmp_path):
    from types import SimpleNamespace

    from cmd_queue.main import CmdQueueCLI

    def unexpected_read():
        raise AssertionError('already have the backend result')

    queue = SimpleNamespace(
        num_real_jobs=1, run=lambda: {'failed': 1}, read_state=unexpected_read
    )
    monkeypatch.setattr(CmdQueueCLI.run, '_build_queue', lambda config: queue)
    kwargs = {'qname': 'q', 'dpath': str(tmp_path)}
    assert CmdQueueCLI.run.main(argv=0, **kwargs) == 1
    queue.run = lambda: {}
    assert CmdQueueCLI.run.main(argv=0, **kwargs) == 0
    assert 'empty' not in capsys.readouterr().out

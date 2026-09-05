#!/usr/bin/env python3
# PYTHON_ARGCOMPLETE_OK
"""
This is the main script for the cmd_queue CLI. The :class:`CmdQueueConfig`
defines the available options and its docstring provides a quick tutorial.
For help run:

.. code:: bash

    cmd_queue --help

"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Callable, Sequence

import kwconf as kw
import rich
import ubelt as ub

__todo__ = """

- [ ] Currently any operation on a CLI queue will read and rewrite an entire
      json file. This is noticeably sluggish when working in bash. Instead we
      should abstract this with the concept of a CLIQueueDatabase. Its initial
      implementation would effectively do the same thing, but then we could
      test and compare alternative implementations of this API. For instance,
      we could write files to a folder and then collect all files at the end so
      multiple jobs could be written simultaniously.

"""


def _testcase():
    r"""

    ..code bash:
        cmd_queue new test_queue
        # cmd_queue submit test_queue --command="
        #      python -c 'import sys; print(sys.argv)' \
        #              --key=val \
        #              --flag \
        #              --yaml_arg='
        #                  yaml: mappings
        #                  are: useful
        #              ' \
        #              --final=arg \
        #              positional
        #      "

        cmd_queue submit test_queue -- \
             python -c 'import sys; print(sys.argv)' \
                     --key=val \
                     --flag \
                     --yaml_arg='
                         yaml: mappings
                         are: useful
                     ' \
                     --final=arg \
                     positional

        cmd_queue show test_queue
        cmd_queue run test_queue --backend=serial
        cmd_queue run test_queue --backend=tmux

    """


if TYPE_CHECKING:
    import cmd_queue


CMD_QUEUE_TMUX_SESSION_PREFIXES = ('cmdq_', 'cmdq-monitor-')


# Everything after a bare ``--`` on a ``submit`` command line is the job, not
# arguments to this CLI. It is taken out of argv before the parser ever sees
# it, which is the only way `-- python -c "..." --foo bar` can work: argparse
# would otherwise try to own `--foo`, and a positional with ``nargs='*'``
# fights the ``--command`` option for the same destination (on Python 3.13 the
# empty positional wins and the command is silently lost).
_COMMAND_TAIL: 'list[str] | None' = None


def _split_command_tail(
    argv: Sequence[str],
) -> 'tuple[list[str], list[str] | None]':
    """Split a ``submit ... -- <command>`` argv at the first bare ``--``.

    Returns the arguments this CLI should parse and the job's argv, or
    ``None`` when there is no ``--`` to split on. Only ``submit`` takes a
    trailing command, so no other subcommand is touched.

    Example:
        >>> from cmd_queue.main import _split_command_tail
        >>> _split_command_tail(['submit', 'Q', '--jobname', 'sri', '--',
        ...                      'bash', '-c', 'echo hi; sleep 1'])
        (['submit', 'Q', '--jobname', 'sri'], ['bash', '-c', 'echo hi; sleep 1'])
        >>> _split_command_tail(['run', 'Q', '--backend=tmux'])
        (['run', 'Q', '--backend=tmux'], None)
    """
    argv = [str(a) for a in argv]
    try:
        index = argv.index('--')
    except ValueError:
        return argv, None
    if 'submit' not in argv[:index]:
        return argv, None
    return argv[:index], argv[index + 1:]


def _reconstruct_bash(command: 'str | Sequence[str] | None') -> str:
    """Rebuild the bash line a user meant from the argv they typed.

    A sequence of two or more arguments is joined with shell quoting, so the
    command the worker runs receives exactly the argv that was typed. A single
    argument is used verbatim: the user quoted a bash line themselves
    (``-- 'cowsay MOO && sleep 1'``), and quoting it again would hand bash one
    enormous word and a `command not found`.

    Example:
        >>> from cmd_queue.main import _reconstruct_bash
        >>> _reconstruct_bash(['bash', '-c', 'echo hi; sleep 1'])
        "bash -c 'echo hi; sleep 1'"
        >>> _reconstruct_bash(['cowsay MOO && sleep 1'])
        'cowsay MOO && sleep 1'
        >>> _reconstruct_bash('already a string')
        'already a string'
    """
    import shlex

    if command is None:
        return ''
    if isinstance(command, str):
        return command
    parts = [str(part) for part in command]
    if not parts:
        return ''
    if len(parts) == 1:
        return parts[0]
    return shlex.join(parts)


def _is_cmd_queue_tmux_session_id(session_id: str) -> bool:
    """Return True if ``session_id`` looks managed by cmd_queue.

    Worker sessions use the historical ``cmdq_`` prefix. Detached monitor
    sessions spawned by ``monitor='hybrid'`` / ``monitor='tmux'`` use
    ``cmdq-monitor-`` so cleanup must include both families.
    """
    return session_id.startswith(CMD_QUEUE_TMUX_SESSION_PREFIXES)


def _cmd_queue_tmux_session_ids(sessions: list[dict[str, str]]) -> list[str]:
    """Extract cmd_queue-owned tmux session ids from ``tmux.list_sessions``."""
    return [
        session['id']
        for session in sessions
        if _is_cmd_queue_tmux_session_id(session['id'])
    ]


class CommonConfig(kw.Config):
    qname = kw.Value(None, position=1, help='name of the CLI queue')

    dpath = kw.Value(
        'auto',
        help=ub.paragraph(
            """
        The path the CLI will use to store intermediate files. Defaults to $XDG_CACHE/.cache/cmd_queue/cli
        """
        ),
    )

    verbose = kw.Value(1, help='verbosity level')

    def __post_init__(config) -> None:
        if config['dpath'] == 'auto':
            config['dpath'] = str(ub.Path.appdir('cmd_queue/cli'))

    def cli_queue_dpath(config) -> ub.Path:
        """Directory holding this CLI's intermediate queue files.

        Defined as a method rather than an attribute/property because kwconf's
        metaclass collects class-level data attributes as config fields.
        """
        return ub.Path(config['dpath'])

    def cli_queue_fpath(config) -> ub.Path:
        """Path to this queue's ``*.cmd_queue.json`` state file."""
        return config.cli_queue_dpath() / (
            str(config['qname']) + '.cmd_queue.json'
        )

    @classmethod
    def main(
        cls, argv: Sequence[str] | str | int | None = 1, **kwargs: Any
    ) -> Any:
        # ``argv=1``/True reads sys.argv; ``argv=0``/False uses only ``data``.
        # kwconf's ``cli`` takes a bool (not int) for the sys.argv toggle.
        if isinstance(argv, int):
            argv = bool(argv)
        config = cls.cli(
            argv=argv, data=kwargs, strict=True, special_options=True
        )
        if config.verbose:
            # ub.urepr's return type is unioned with a tuple form for
            # the json branch; the str cast is always-safe here.
            rich.print('config = ' + str(ub.urepr(config, nl=1)))
        # Return, do not discard: an action's status is this CLI's exit code.
        return config.run()


class CommonShowRun(CommonConfig):
    workers = kw.Value(
        1, help='number of concurrent queues for the tmux backend.'
    )

    backend = kw.Value(
        'tmux',
        help='the execution backend to use',
        choices=['tmux', 'slurm', 'serial', 'airflow'],
    )

    gpus = kw.Value(
        None,
        parser='csv',
        help='a comma separated list of the gpu numbers to spread across. tmux backend only.',
    )

    def _build_queue(config) -> 'cmd_queue.Queue':
        import json

        import cmd_queue

        queue = cmd_queue.Queue.create(
            size=max(1, config['workers']),
            backend=config['backend'],
            name=config['qname'],
            gpus=config['gpus'],
        )
        # Run a new CLI queue
        data = json.loads(config.cli_queue_fpath().read_text())
        print('data = {}'.format(ub.urepr(data, nl=1)))
        row = None
        try:
            for row in data:
                if row['type'] == 'header':
                    bash_command = row['header']
                    if isinstance(bash_command, list):
                        bash_command = ' '.join([str(p) for p in bash_command])
                    queue.add_header_command(bash_command)
                elif row['type'] == 'command':
                    bash_command = _reconstruct_bash(row['command'])
                    # ``ub.udict.__and__`` accepts an iterable of keys.
                    submitkw = ub.udict(row) & {'name', 'depends', 'worker'}  # ty: ignore[unsupported-operator]
                    print('\n\n\n')
                    print(f'submitkw={submitkw}')
                    print(
                        'bash_command = {}'.format(ub.urepr(bash_command, nl=1))
                    )
                    print('\n\n\n')
                    queue.submit(bash_command, log=False, **submitkw)
        except Exception:
            print('row = {}'.format(ub.urepr(row, nl=1)))
            raise
        return queue


class CmdQueueCLI(kw.ModalCLI):
    r"""
    The cmd_queue CLI for building, executing, and managing queues from bash.

    This is a modal CLI where "action" will specify the main behavior.
    Most behaviors are related to creating and submitting custom queues.

    The ``cleanup`` action is for helping to manage the tmux backend, mainly
    killing worker sessions named ``"cmdq_*"`` and detached monitor sessions
    named ``"cmdq-monitor-*"``.

    Quickstart
    ##########

    .. code:: bash

        # Create a new queue
        cmd_queue new "my_queue"

        # Submit a job to it
        cmd_queue submit "my_queue" --  echo "\"my first job\""

        # Show the generated script
        cmd_queue show "my_queue"

        # Create multiple items in a bash array, and loop over that array
        items=(
            "item1" "item2" "item3" "item4" "item5" "item6"
            "item7" "item8" "item9" "item10" "item11" "item12"
        )
        for item in "${items[@]}"; do

            # For each item, we create a job to be run in the queue
            cmd_queue submit "my_queue" --  echo "\"process output for --item=$item\""
        done

        # Show the generated script
        cmd_queue show "my_queue"

        # Execute your queue.
        cmd_queue run "my_queue" --backend=serial


    Step 1:  Initialize a new queue
    ###############################

    .. code:: bash

        cmd_queue new "my_cli_queue"

        # Note if you are working in a virtualenv you need to specify a header
        # to activate it if you are going to use the tmux or slurm backend
        # (serial will work without this)

        # e.g. for conda
        cmd_queue new "my_cli_queue" --header="conda activate myenv"

        # e.g. for pyenv
        cmd_queue new "my_cli_queue" --header="pyenv shell 3.11.0 && source $PYENV_ROOT/versions/3.11.0/envs/pyenv3.11.0/bin/activate"

    Step 2:  Initialize a new queue
    ###############################

    .. code:: bash

        cmd_queue submit "my_cli_queue" --  echo hello world
        cmd_queue submit "my_cli_queue" --  echo "hello world"
        cmd_queue submit "my_cli_queue" -- cowsay hello world
        # Quotes are necessary if we are using bash constructs like &&
        cmd_queue submit "my_cli_queue" -- 'cowsay MOO && sleep 1'
        cmd_queue submit "my_cli_queue" -- 'cowsay MOOOO && sleep 2'
        cmd_queue submit "my_cli_queue" -- 'cowsay MOOOOOO && sleep 3'
        cmd_queue submit "my_cli_queue" -- 'cowsay MOOOOOOOO && sleep 4'

    Step 3:  Inspect your commands before you run
    #############################################

    .. code:: bash

        cmd_queue show "my_cli_queue"

    Step 4:  Run your commands
    ##########################

    .. code:: bash

        # Run using the serial backend
        cmd_queue run "my_cli_queue" --backend=serial

        # Run using the tmux backend
        cmd_queue run "my_cli_queue" --backend=tmux --workers=2

    Extra: other features
    #####################

    .. code:: bash

        # List all the known queues you've created
        cmd_queue list

        # Cleanup tmux sessions (useful when jobs are failing)
        cmd_queue cleanup

    Writing the command
    ###################

    Everything after the first bare ``--`` on a ``submit`` line is the job.
    It is taken off the command line before this CLI parses anything, so it
    is never mistaken for our arguments and needs no escaping:

    .. code:: bash

        cmd_queue submit my_queue --jobname train -- \
            python -m my.train --workers 8 --lr=1e-3

    The arguments are rejoined with shell quoting, so the job receives the
    argv that was typed. A single argument is used verbatim, which is how a
    quoted bash line keeps its operators:

    .. code:: bash

        cmd_queue submit my_queue -- 'cowsay MOO && sleep 1'

    ``cmd_queue run`` exits 1 if any job in the queue failed.

    """

    class cleanup(CommonConfig):
        """
        cleanup tmux sessions
        """

        yes = kw.Flag(
            False,
            help='if True say yes to prompts',
            short_alias=['y'],
        )

        __command__ = 'cleanup'

        def run(config) -> None:
            from cmd_queue.util.util_tmux import tmux

            sessions = tmux.list_sessions()
            print('sessions = {}'.format(ub.urepr(sessions, nl=1)))

            # Cleanup worker sessions and detached monitor sessions.
            sessions_ids = _cmd_queue_tmux_session_ids(sessions)
            print('sessions_ids = {}'.format(ub.urepr(sessions_ids, nl=1)))
            from rich import prompt

            if config.yes or prompt.Confirm.ask('Do you want to kill these?'):
                for session_id in sessions_ids:
                    tmux.kill_session(session_id)

    class run(CommonShowRun):
        """
        run a queue
        """

        __command__ = 'run'

        def run(config) -> int:
            """
            Returns 1 if any job in the queue failed, so that a caller can
            check `$?` rather than parse the monitor's output.
            """
            queue = config._build_queue()
            queue.run()
            try:
                state = queue.read_state()
            except Exception:  # noqa: BLE001
                return 0
            if not state.get('total', 0):
                rich.print(
                    '[yellow]warning[/yellow]: the queue was empty; nothing ran'
                )
                return 0
            return 1 if state.get('failed', 0) else 0

    class monitor(CommonConfig):
        """
        Monitor an already-running queue.

        Locates the queue by name (via the active-queue index that ``run``
        populates), by manifest path, or by the queue's working directory.
        Useful for reattaching to a queue whose ``run()`` invocation has
        ended (e.g. shell closed) while workers are still active, and as
        the entry point used by the tmux monitor backend to host the
        status UI in its own session.
        """

        __command__ = 'monitor'

        manifest = kw.Value(
            None,
            help=ub.paragraph(
                """
            Optional explicit path to the monitor manifest JSON. If
            given, this overrides positional name resolution.
            """
            ),
        )

        onfail = kw.Value(
            '',
            choices=['', 'kill'],
            help=ub.paragraph(
                """
            What to do if the queue ends with at least one failure.
            ``kill`` cancels still-running workers; ``''`` leaves them.
            """
            ),
        )

        onexit = kw.Value(
            '',
            choices=['', 'capture'],
            help=ub.paragraph(
                """
            What to do once the queue is fully done. ``capture`` runs the
            backend's capture step (e.g. dump tmux pane contents).
            """
            ),
        )

        refresh_rate = kw.Value(0.4, help='monitor refresh rate, seconds')

        with_textual = kw.Value(
            False,
            help=(
                'use the textual UI instead of the rich monitor '
                '(tmux backend only; opt-in, pass 1 to enable)'
            ),
        )

        def run(config) -> None:
            from cmd_queue import monitor_manifest as mm

            if config.manifest:
                manifest_path = ub.Path(config.manifest).expand().absolute()
                if not manifest_path.exists():
                    raise FileNotFoundError(manifest_path)
            else:
                target = config['qname']
                if not target:
                    raise SystemExit(
                        'cmd_queue monitor requires either a queue name '
                        '(positional) or --manifest=<path>'
                    )
                manifest_path = mm.resolve_manifest(target)
            if config.verbose:
                rich.print(
                    f'Loading monitor manifest from [bold]{manifest_path}[/bold]'
                )
            queue = mm.load_queue_for_monitoring(manifest_path)
            kwargs = {}
            try:
                kwargs['refresh_rate'] = config.refresh_rate
            except Exception:
                pass
            if 'with_textual' in queue.monitor.__code__.co_varnames:
                kwargs['with_textual'] = config.with_textual
            # monitor() owns post-run cleanup; only forward the kwargs the
            # backend's monitor signature actually accepts.
            varnames = queue.monitor.__code__.co_varnames
            if 'onfail' in varnames:
                kwargs['onfail'] = config.onfail
            if 'onexit' in varnames:
                kwargs['onexit'] = config.onexit
            queue.monitor(**kwargs)

    class show(CommonShowRun):
        """
        display a queue
        """

        __command__ = 'show'

        def run(config) -> None:
            queue = config._build_queue()
            queue.print_commands()
            queue.print_graph()

    class submit(CommonConfig):
        """
        submit a job to a queue
        """

        __command__ = 'submit'

        jobname = kw.Value(
            None, help='for submit, this is the name of the new job'
        )
        depends = kw.Value(
            None, parser='csv', help='comma separated jobnames to depend on'
        )
        worker = kw.Value(
            None,
            help=ub.paragraph(
                """
            Name of the worker to run this job in (tmux backend only). Jobs
            sharing a worker name run in that one tmux session, in submission
            order, and the session is named for it -- `cmdq_<queue>_<worker>`
            rather than `cmdq_<queue>_<NNN>` -- so `C-b s` lists work by name.
            Named workers are in addition to `--workers`, which sizes the pool
            the unnamed jobs are spread across. Other backends ignore it.
            """
            ),
        )

        command = kw.Value(
            None,
            parser=str,
            position=2,
            nargs='*',
            help=ub.paragraph(
                """
            Specifies the bash command to queue. Write it after `--`, exactly
            as it would be typed into bash: everything following the first
            bare `--` is taken as the job and is never parsed as an argument
            to this CLI, so a job may carry flags of its own. The arguments
            are rejoined with shell quoting, so the command receives the argv
            that was typed. A single argument is used verbatim, which is how
            a quoted bash line (`-- 'a && b'`) keeps its operators.
            """
            ),
        )

        def run(config) -> None:
            r"""
            Example:
                from cmd_queue.main import *  # NOQA
                CmdQueueCLI.new.main(argv=0, qname='test-queue')
                CmdQueueCLI.submit.main(argv=0, qname='test-queue', command=['echo', 'hello', 'world'])
                CmdQueueCLI.show.main(argv=0, qname='test-queue')
                CmdQueueCLI.run.main(argv=0, qname='test-queue')

                CmdQueueCLI.new.main(argv='test-queue')
                CmdQueueCLI.submit.main(argv='test-queue echo hello world')
                CmdQueueCLI.submit.main(argv='test-queue -- echo hello world')
                CmdQueueCLI.show.main(argv='test-queue')
                CmdQueueCLI.run.main(argv='test-queue')

                ub.cmd('cmd_queue new test-queue', system=True, verbose=3)
                ub.cmd('cmd_queue submit test-queue hello world', system=True, verbose=3)
                ub.cmd('cmd_queue submit test-queue -- echo hello world', system=True, verbose=3)
                ub.cmd(ub.codeblock(
                    '''
                    cmd_queue submit test-queue -- \
                            python -c "if 1:
                                import ubelt as ub
                                print(ub.modname_to_modpath('ubelt'))
                            "
                    '''), system=True, verbose=3)
                ub.cmd('cmd_queue show test-queue', system=True, verbose=3)
                ub.cmd('cmd_queue run test-queue --backend=serial', system=True, verbose=3)


                cmd_queue new test-queue
                cmd_queue submit test-queue hello world
                cmd_queue submit test-queue -- echo hello world
                cmd_queue submit test-queue -- \
                        python -c "if 1:
                            import ubelt as ub
                            print(ub.modname_to_modpath('ubelt'))
                        "
                cmd_queue submit test-queue -- python -c "import sys; print(sys.argv)" --foo bar --baz biz
                cmd_queue show test-queue
                cmd_queue run test-queue --backend=serial
                cmd_queue run test-queue --backend=tmux

            Example:
                ub.cmd('cmd_queue test-queue')
            """
            import json

            # The job's argv was taken out of the command line before the
            # parser ran (see _split_command_tail), so it arrives here rather
            # than in config['command'].
            command = config['command']
            if _COMMAND_TAIL is not None:
                command = list(_COMMAND_TAIL)
            if not config['qname'] and command:
                # `cmd_queue submit --jobname job1 -- myqueue echo hi` puts the
                # queue name after the `--` (tests/test_cli.py writes it that
                # way). The parser never saw it, so the first thing in the job
                # is the queue name. Ask the parser rather than guess: this
                # only fires when it found no queue name of its own.
                config['qname'] = command.pop(0)
            if not command:
                raise ValueError(
                    'submit was given no command. Write it after a `--`, '
                    'e.g. cmd_queue submit myqueue --jobname foo -- '
                    'bash -c "echo hi"'
                )

            if config.verbose:
                # The job's argv never reaches the parsed config, so show what
                # was actually queued rather than the empty field above.
                rich.print(
                    'queued command = ' + repr(_reconstruct_bash(command))
                )

            # Run a new CLI queue
            data = json.loads(config.cli_queue_fpath().read_text())
            row = {'type': 'command', 'command': command}
            if config.jobname:
                row['name'] = config.jobname
            if config.depends:
                row['depends'] = config.depends
            if config.worker:
                row['worker'] = config.worker
            data.append(row)
            config.cli_queue_fpath().write_text(json.dumps(data))

    class new(CommonConfig):
        """
        create a new queue
        """

        __command__ = 'new'
        header = kw.Value(
            None,
            help='a header command to execute in every session (e.g. activating a virtualenv). Only used when action is new',
        )

        def run(config) -> None:
            import json

            # Start a new CLI queue
            data = []
            config = config
            config.cli_queue_fpath().parent.ensuredir()

            if config.header is not None:
                data.append({'type': 'header', 'header': config.header})

            config.cli_queue_fpath().write_text(json.dumps(data))

    class list(CommonConfig):
        """
        display available queues
        """

        __command__ = 'list'

        def run(config) -> None:
            print(
                ub.urepr(
                    list(config.cli_queue_dpath().glob('*.cmd_queue.json'))
                )
            )


def main(argv: Sequence[str] | str | None = None, **kwargs: Any) -> Any:
    """The console entry point.

    Takes the job's argv off a ``submit`` command line before the parser
    runs, so a command can be written the way it would be typed into bash --
    ``cmd_queue submit Q --jobname sri -- python -m thing --flag=1`` -- with
    no escaping and no argument of the job's mistaken for one of ours.
    """
    import shlex
    import sys

    global _COMMAND_TAIL
    if argv is None:
        argv = sys.argv[1:]
    elif isinstance(argv, str):
        argv = shlex.split(argv)
    head, _COMMAND_TAIL = _split_command_tail(argv)
    return CmdQueueCLI.main(argv=head, **kwargs)


if __name__ == '__main__':
    """

    CommandLine:
        python ~/code/cmd_queue/cmd_queue/__main__.py
        python -m cmd_queue cleanup
    """
    import sys

    sys.exit(main())

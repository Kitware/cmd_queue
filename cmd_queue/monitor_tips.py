"""
Context-aware hints for watching a running queue.

The monitor already tells you one true thing -- ``cmd_queue monitor
--manifest=...`` -- but it tells you the same thing everywhere, and it is the
least useful answer in the most common case. Someone watching from inside tmux
does not need a command to reattach from a fresh shell; they need to know that
the workers are tmux sessions they can already reach, and which key gets them
there.

So the advice depends on where you are asking from:

- **Inside tmux.** The workers are sessions on the server you are attached to.
  tmux's own session list reaches any of them, and detaching leaves everything
  running. That is more useful than a reattach command, and it is the case the
  old hint got wrong.
- **Outside tmux.** The reattach command is the answer, because there is no
  client to switch.
- **No tmux at all** (serial, slurm): neither applies, so neither is offered.

The prefix key is READ FROM TMUX, not assumed. ``C-b`` is only the default and
remapping it to ``C-a`` is one of the most common customizations there is;
printing a key the reader's tmux does not use is worse than printing nothing,
because it looks authoritative and fails silently.
"""

from __future__ import annotations

import os
from typing import Any, List, Optional, Tuple

__all__ = [
    'inside_tmux',
    'tmux_prefix',
    'monitoring_tips',
    'tips_renderable',
    'hint_line',
]

#: A tip is (key-or-command, what it does).
Tip = Tuple[str, str]

#: Resolved once per process. The prefix cannot change under a running client
#: without the user re-sourcing their config, and shelling out to tmux for
#: every repaint of a live display would be absurd.
_PREFIX_CACHE: Optional[str] = None


def inside_tmux() -> bool:
    """
    Whether this process is running inside a tmux client.

    Returns:
        bool: true when ``$TMUX`` is set, which tmux sets for every process it
            spawns and which nothing else sets.
    """
    return bool(os.environ.get('TMUX'))


def tmux_prefix(default: str = 'C-b') -> str:
    """
    The tmux prefix key actually configured, not the documented default.

    Args:
        default: what to report when tmux cannot be asked.

    Returns:
        str: e.g. ``'C-b'`` or ``'C-a'``.

    Example:
        >>> from cmd_queue.monitor_tips import tmux_prefix
        >>> isinstance(tmux_prefix(), str)
        True
    """
    global _PREFIX_CACHE
    if _PREFIX_CACHE is not None:
        return _PREFIX_CACHE

    prefix = default
    try:
        import subprocess

        out = subprocess.run(
            ['tmux', 'show-options', '-gv', 'prefix'],
            capture_output=True,
            text=True,
            timeout=2,
        )
        # tmux spells it `C-b`; a server that is not running exits non-zero.
        if out.returncode == 0 and out.stdout.strip():
            prefix = out.stdout.strip()
    except Exception:
        # No tmux, no server, or a tmux too old for this option. The default is
        # right often enough, and a wrong tip here is cosmetic.
        pass

    _PREFIX_CACHE = prefix
    return prefix


def monitoring_tips(
    session_name: Optional[str] = None,
    manifest_path: Optional[Any] = None,
    *,
    has_tmux_workers: bool = True,
) -> List[Tip]:
    """
    What this reader can usefully do right now, most immediate first.

    Args:
        session_name: attachable monitor session, when one exists. Enables the
            ``[a]`` tip, whose verb depends on whether a client already exists
            to switch.
        manifest_path: path to the run's monitor manifest, when one was
            written. Enables the reattach-from-another-shell tip.
        has_tmux_workers: whether the queue's jobs are tmux sessions. False for
            serial and slurm backends, where the tmux navigation tips would be
            advice about something that is not there.

    Returns:
        List[Tip]: (key or command, description) pairs.

    Example:
        >>> from cmd_queue.monitor_tips import monitoring_tips
        >>> tips = monitoring_tips('cmdq_monitor', '/tmp/m.json')
        >>> keys = [key for key, _ in tips]
        >>> '[q]' in keys
        True
    """
    within = inside_tmux()
    tips: List[Tip] = []

    if session_name is not None:
        verb = 'switch this client to' if within else 'attach to'
        tips.append(('[a]', f"{verb} the monitor session '{session_name}'"))

    tips.append(('[q]', 'stop watching -- the queue keeps running'))

    if has_tmux_workers and within:
        prefix = tmux_prefix()
        # The reason this module exists: from inside tmux the workers are
        # already reachable, and tmux's own navigation is the way to reach
        # them. Naming the sessions is deliberate -- one per worker, so the
        # list IS the list of workers.
        tips.append(
            (
                f'{prefix} s',
                'tmux session list -- every worker is a session here',
            )
        )
        tips.append(
            (
                f'{prefix} w',
                'window list across sessions',
            )
        )
        tips.append(
            (
                f'{prefix} d',
                'detach the terminal; every job keeps running',
            )
        )
    elif has_tmux_workers:
        tips.append(
            (
                'tmux ls',
                'list the worker sessions; `tmux attach -t <name>` to watch one',
            )
        )

    if manifest_path is not None:
        tips.append(
            (
                f'cmd_queue monitor --manifest={manifest_path}',
                'reopen this monitor from any shell, any time',
            )
        )

    return tips


def tips_renderable(
    session_name: Optional[str] = None,
    manifest_path: Optional[Any] = None,
    *,
    has_tmux_workers: bool = True,
    title: str = 'Watching this queue',
) -> Any:
    """
    The tips as a rich table, for a help panel.

    Returns:
        rich.table.Table
    """
    import rich.table
    from rich.console import Group
    from rich.text import Text

    table = rich.table.Table(
        title=title, show_header=False, box=None, padding=(0, 2, 0, 0)
    )
    table.add_column(style='bold', no_wrap=True)
    table.add_column(style='dim')

    tips = monitoring_tips(
        session_name, manifest_path, has_tmux_workers=has_tmux_workers
    )

    # The reattach command is a command, not a keystroke. In the key column it
    # sets the column width to its own length and squeezes every description
    # into a ribbon, so it goes underneath on its own line -- where it is also
    # easier to select and copy.
    command_prefix = 'cmd_queue monitor'
    rows = [t for t in tips if not t[0].startswith(command_prefix)]
    commands = [t for t in tips if t[0].startswith(command_prefix)]

    for key, description in rows:
        # Text(), not markup: a key like `[a]` IS valid rich markup for a
        # style tag, so passing it as a string renders nothing at all.
        table.add_row(Text(key), Text(description))

    if not commands:
        return table

    parts: List[Any] = [table]
    for command, description in commands:
        parts.append(Text(f'\n{description}:', style='dim'))
        parts.append(Text(f'  {command}', style='bold'))
    return Group(*parts)


def hint_line(
    manifest_path: Optional[Any] = None,
    *,
    has_tmux_workers: bool = True,
    help_key: str = 'h',
) -> str:
    """
    The one-line hint printed above a live monitor.

    Replaces a bare ``To reattach: ...``, which is the right advice only from
    outside tmux. Inside, lead with the navigation the reader can use now and
    point at the full list rather than spending the line on a command they do
    not need yet.

    Args:
        manifest_path: monitor manifest, when one was written.
        has_tmux_workers: see :func:`monitoring_tips`.
        help_key: the key that opens the full tips panel.

    Returns:
        str: rich markup, already dimmed.

    Example:
        >>> from cmd_queue.monitor_tips import hint_line
        >>> 'reattach' in hint_line('/tmp/m.json', has_tmux_workers=False)
        True
    """
    if has_tmux_workers and inside_tmux():
        prefix = tmux_prefix()
        return (
            f'[dim]In tmux: [bold]{prefix} s[/bold] lists the worker sessions'
            f'  -  [bold]\\[{help_key}][/bold] for more[/dim]'
        )
    if manifest_path is not None:
        return (
            f'[dim]To reattach: cmd_queue monitor --manifest={manifest_path}'
            f'  -  [bold]\\[{help_key}][/bold] for more[/dim]'
        )
    return f'[dim]Press [bold]\\[{help_key}][/bold] for monitoring tips[/dim]'

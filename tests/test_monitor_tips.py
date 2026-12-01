"""
The monitoring tips are context-dependent, and that dependence IS the feature.
A tip that is correct everywhere would not have needed a module.
"""

import pytest

from cmd_queue import monitor_tips


@pytest.fixture(autouse=True)
def _stable_prefix(monkeypatch):
    """Pin the prefix so tests do not depend on the developer's tmux config,
    and do not shell out. The cache is process-wide, so it has to be cleared
    both ways round or the first test to run decides for the rest."""
    monkeypatch.setattr(monitor_tips, '_PREFIX_CACHE', 'C-b')
    yield
    monkeypatch.setattr(monitor_tips, '_PREFIX_CACHE', None)


def _keys(*args, **kwargs):
    return [key for key, _ in monitor_tips.monitoring_tips(*args, **kwargs)]


def test_inside_tmux_offers_navigation(monkeypatch):
    """The case the old hint got wrong: the reader is already attached to a
    server whose sessions are the workers."""
    monkeypatch.setenv('TMUX', '/tmp/tmux-1000/default,123,0')
    keys = _keys('mon', '/tmp/m.json')
    assert 'C-b s' in keys
    assert 'C-b d' in keys
    assert 'tmux ls' not in keys


def test_outside_tmux_does_not(monkeypatch):
    """No client to switch, so session-navigation keys would do nothing."""
    monkeypatch.delenv('TMUX', raising=False)
    keys = _keys('mon', '/tmp/m.json')
    assert 'C-b s' not in keys
    assert 'tmux ls' in keys


def test_the_attach_verb_follows_the_context(monkeypatch):
    """`attach` and `switch-client` are different tmux operations and only one
    of them works from where the reader is standing."""
    monkeypatch.setenv('TMUX', '/tmp/tmux-1000/default,123,0')
    inside = dict(monitor_tips.monitoring_tips('mon'))['[a]']
    monkeypatch.delenv('TMUX', raising=False)
    outside = dict(monitor_tips.monitoring_tips('mon'))['[a]']
    assert 'switch' in inside
    assert 'attach' in outside


def test_no_tmux_workers_means_no_tmux_advice(monkeypatch):
    """Serial and slurm queues have no worker sessions; advertising tmux
    navigation there is advice about something that does not exist."""
    monkeypatch.setenv('TMUX', '/tmp/tmux-1000/default,123,0')
    keys = _keys(None, '/tmp/m.json', has_tmux_workers=False)
    assert not any('C-b' in key for key in keys)
    assert 'tmux ls' not in keys
    # Quitting still works, and the manifest is still reachable.
    assert '[q]' in keys
    assert any(key.startswith('cmd_queue monitor') for key in keys)


def test_quit_is_always_offered(monkeypatch):
    """However little else is true, the reader can always stop watching --
    and needs to know the queue survives it."""
    for tmux_val in (None, '/tmp/tmux-1000/default,123,0'):
        if tmux_val is None:
            monkeypatch.delenv('TMUX', raising=False)
        else:
            monkeypatch.setenv('TMUX', tmux_val)
        tips = dict(monitor_tips.monitoring_tips())
        assert 'keeps running' in tips['[q]']


def test_no_attach_session_means_no_attach_tip(monkeypatch):
    monkeypatch.setenv('TMUX', '/tmp/tmux-1000/default,123,0')
    assert '[a]' not in _keys(None, '/tmp/m.json')


def test_the_hint_line_leads_with_what_is_usable(monkeypatch):
    """One line, so it has to spend it on the thing the reader can act on."""
    monkeypatch.setenv('TMUX', '/tmp/tmux-1000/default,123,0')
    inside = monitor_tips.hint_line('/tmp/m.json')
    assert 'C-b s' in inside
    assert 'To reattach' not in inside

    monkeypatch.delenv('TMUX', raising=False)
    outside = monitor_tips.hint_line('/tmp/m.json')
    assert 'To reattach' in outside
    assert '/tmp/m.json' in outside


def test_the_hint_line_always_points_at_the_full_list(monkeypatch):
    monkeypatch.delenv('TMUX', raising=False)
    for manifest in (None, '/tmp/m.json'):
        assert '[h]' in monitor_tips.hint_line(manifest)


def test_tips_render_their_keys(monkeypatch):
    """`[a]` is valid rich markup for a style tag. Passed as a string it
    renders as nothing at all, which is how this was first written."""
    import rich.console

    monkeypatch.setenv('TMUX', '/tmp/tmux-1000/default,123,0')
    console = rich.console.Console(width=100, file=__import__('io').StringIO())
    console.print(monitor_tips.tips_renderable('mon', '/tmp/m.json'))

    import io

    assert isinstance(console.file, io.StringIO)

    out = console.file.getvalue()
    assert '[a]' in out
    assert '[q]' in out
    assert 'C-b s' in out


def test_the_prefix_is_read_not_assumed(monkeypatch):
    """Remapping the prefix to C-a is among the most common tmux
    customizations; a hardcoded C-b would be confidently wrong."""
    monkeypatch.setattr(monitor_tips, '_PREFIX_CACHE', None)

    class _Result:
        returncode = 0
        stdout = 'C-a\n'

    import subprocess

    monkeypatch.setattr(subprocess, 'run', lambda *a, **k: _Result())
    assert monitor_tips.tmux_prefix() == 'C-a'


def test_a_missing_tmux_falls_back_quietly(monkeypatch):
    """No tmux server, or a tmux too old for the option. A cosmetic hint must
    never take down a monitor."""
    monkeypatch.setattr(monitor_tips, '_PREFIX_CACHE', None)

    import subprocess

    def _boom(*args, **kwargs):
        raise FileNotFoundError('tmux')

    monkeypatch.setattr(subprocess, 'run', _boom)
    assert monitor_tips.tmux_prefix() == 'C-b'

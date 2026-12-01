"""Tests for cmd_queue cleanup helpers."""

from __future__ import annotations


def test_cmd_queue_cleanup_matches_workers_and_monitors():
    from cmd_queue.main import _cmd_queue_tmux_session_ids

    sessions = [
        {'id': 'cmdq_worker_abc', 'rest': '...'},
        {'id': 'cmdq-monitor-worker_abc', 'rest': '...'},
        {'id': 'cmdq-monitor-slurm_abc', 'rest': '...'},
        {'id': 'unrelated', 'rest': '...'},
        {'id': 'my-cmdq-monitor-note', 'rest': '...'},
    ]

    assert _cmd_queue_tmux_session_ids(sessions) == [
        'cmdq_worker_abc',
        'cmdq-monitor-worker_abc',
        'cmdq-monitor-slurm_abc',
    ]


def test_cmd_queue_cleanup_prefix_predicate():
    from cmd_queue.main import _is_cmd_queue_tmux_session_id

    assert _is_cmd_queue_tmux_session_id('cmdq_worker')
    assert _is_cmd_queue_tmux_session_id('cmdq-monitor-worker')
    assert not _is_cmd_queue_tmux_session_id('cmdqmonitor-worker')
    assert not _is_cmd_queue_tmux_session_id('other-cmdq-monitor-worker')


def test_scoped_cleanup_uses_existing_manifest_for_ambiguous_names(
    monkeypatch, tmp_path
):
    from cmd_queue import monitor_manifest as mm
    from cmd_queue.util.util_tmux import scoped_session_ids

    own = 'cmdq_train_long_gpu_0_custom_root'
    other = 'cmdq_train_long_other_gpu_0_custom_root'
    manifest_path = tmp_path / 'manifest.json'
    mm.write_manifest(
        {
            'backend': 'tmux',
            'name': 'train_long',
            'pathid': 'train_long_custom_root',
            'workers': [{'pathid': own}],
        },
        manifest_path,
    )
    index = tmp_path / 'index.json'
    import json

    index.write_text(json.dumps({'manifest_path': str(manifest_path)}))
    monkeypatch.setattr(mm, 'active_index_path', lambda name: index)
    assert scoped_session_ids([own, other], 'train_long') == [own]


def test_scoped_cli_cleanup_skips_overlapping_names(monkeypatch, tmp_path):
    from cmd_queue import monitor_manifest as mm
    from cmd_queue.main import CmdQueueCLI
    from cmd_queue.util.util_tmux import tmux

    own = 'cmdq_train_000_2026-12-01_01234567'
    other = 'cmdq_train_long_000_2026-12-01_01234567'
    monkeypatch.setattr(
        mm, 'active_index_path', lambda name: tmp_path / 'missing.json'
    )
    monkeypatch.setattr(
        tmux, 'list_sessions', lambda: [{'id': own}, {'id': other}]
    )
    killed = []
    monkeypatch.setattr(
        tmux, 'kill_session', lambda sid, **kw: killed.append(sid)
    )

    assert (
        CmdQueueCLI.cleanup.main(
            argv=0, qname='train', dpath=str(tmp_path), yes=True, verbose=0
        )
        == 0
    )
    assert killed == [own]

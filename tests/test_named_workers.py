"""
A named worker is a CONSTRAINT, not a preference. On the tmux backend the
name you give is the tmux session your jobs run in -- all of them, in
submission order, whatever `--workers` says. Where that cannot be honoured
exactly, the queue refuses to build rather than placing a job somewhere else
or renaming the session.
"""


def _worker_jobs(queue):
    """Map worker name -> the names of the real jobs it will run."""
    queue.order_jobs()
    return {
        worker.name: [job.name for job in worker.jobs if not job.bookkeeper]
        for worker in queue.workers
    }


def test_named_workers_are_named_after_the_request():
    from cmd_queue.backends.tmux import TMUXMultiQueue

    queue = TMUXMultiQueue(size=2, name='demo')
    queue.submit('true', name='sri', worker='sri')
    queue.submit('true', name='umd', worker='umd')
    queue.submit('true', name='free1')
    queue.submit('true', name='free2')

    layout = _worker_jobs(queue)
    assert layout['cmdq_demo_sri'] == ['sri']
    assert layout['cmdq_demo_umd'] == ['umd']
    # The unnamed jobs still spread over the `size` numbered workers, which
    # named workers are additional to.
    numbered = {k: v for k, v in layout.items() if k.endswith(('_000', '_001'))}
    assert sorted(sum(numbered.values(), [])) == ['free1', 'free2']


def test_jobs_sharing_a_worker_share_a_session():
    from cmd_queue.backends.tmux import TMUXMultiQueue

    queue = TMUXMultiQueue(size=4, name='aff')
    queue.submit('true', name='a', worker='team')
    queue.submit('true', name='b', worker='team')

    # Four workers were asked for and one is used: affinity beats spreading.
    assert _worker_jobs(queue) == {'cmdq_aff_team': ['a', 'b']}


def test_a_dependency_chain_inherits_the_name_its_jobs_asked_for():
    from cmd_queue.backends.tmux import TMUXMultiQueue

    queue = TMUXMultiQueue(size=2, name='dep')
    first = queue.submit('true', name='one', worker='pipe')
    queue.submit('true', name='two', depends=[first])

    # The unnamed dependent cannot be placed anywhere else: this backend keeps
    # a dependency chain inside one worker.
    assert _worker_jobs(queue) == {'cmdq_dep_pipe': ['one', 'two']}


def test_contradictory_names_in_one_chain_are_an_error():
    import pytest

    from cmd_queue.backends.tmux import TMUXMultiQueue

    queue = TMUXMultiQueue(size=2, name='bad')
    first = queue.submit('true', name='one', worker='x')
    queue.submit('true', name='two', depends=[first], worker='y')

    with pytest.raises(ValueError):
        queue.order_jobs()


def test_named_workers_survive_a_single_worker_queue():
    from cmd_queue.backends.tmux import TMUXMultiQueue

    # size=1 normally collapses everything into one serial worker. A job that
    # asked for a session by name still gets it.
    queue = TMUXMultiQueue(size=1, name='one')
    queue.submit('true', name='a', worker='alpha')
    queue.submit('true', name='b', worker='beta')

    layout = _worker_jobs(queue)
    assert layout == {'cmdq_one_alpha': ['a'], 'cmdq_one_beta': ['b']}


def test_the_session_the_backend_writes_carries_the_name():
    from cmd_queue.backends.tmux import TMUXMultiQueue

    queue = TMUXMultiQueue(size=1, name='written')
    queue.submit('true', name='a', worker='alpha')
    text = queue.finalize_text()
    assert 'cmdq_written_alpha' in text, 'the driver must open the named session'


def test_other_backends_ignore_the_request():
    from cmd_queue.backends.serial import SerialQueue

    queue = SerialQueue(name='serial_ignores')
    job = queue.submit('true', name='a', worker='alpha')
    assert job.worker == 'alpha'
    assert 'true' in queue.finalize_text()


def test_a_name_that_would_need_two_sessions_is_refused():
    """
    A dependency on another worker splits a rank. The named worker's jobs
    would then need one session per rank, which the name cannot promise, so
    the queue refuses instead of inventing a second session name.
    """
    import pytest

    from cmd_queue.backends.tmux import TMUXMultiQueue

    queue = TMUXMultiQueue(size=2, name='split')
    first = queue.submit('true', name='first', worker='team')
    other = queue.submit('true', name='other')
    queue.submit('true', name='second', worker='team', depends=[first, other])

    with pytest.raises(ValueError) as exc:
        queue.order_jobs()
    assert 'team' in str(exc.value)


def test_worker_names_cannot_impersonate_the_numbered_workers():
    import pytest

    from cmd_queue.backends.tmux import TMUXMultiQueue

    queue = TMUXMultiQueue(size=2, name='names')
    with pytest.raises(ValueError):
        queue.submit('true', name='a', worker='000')
    with pytest.raises(ValueError):
        queue.submit('true', name='b', worker='has space')
    with pytest.raises(ValueError):
        queue.submit('true', name='c', worker='../escape')



def test_dots_do_not_collide_with_underscores():
    from cmd_queue.backends.tmux import TMUXMultiQueue

    queue = TMUXMultiQueue(size=2, name='names')
    queue.submit('true', name='a', worker='gpu.0')
    queue.submit('true', name='b', worker='gpu_0')
    assert _worker_jobs(queue) == {
        'cmdq_names_gpu%2E0': ['a'],
        'cmdq_names_gpu_0': ['b'],
    }


def test_interleaved_dependencies_preserve_named_submission_order():
    from cmd_queue.backends.tmux import TMUXMultiQueue

    queue = TMUXMultiQueue(size=2, name='ordered')
    a = queue.submit('echo first', name='a', worker='team')
    queue.submit('echo second', name='b', worker='team')
    queue.submit('echo third', name='c', worker='team', depends=a)
    queue.submit('echo fourth', name='d', worker='team')
    assert _worker_jobs(queue) == {'cmdq_ordered_team': ['a', 'b', 'c', 'd']}

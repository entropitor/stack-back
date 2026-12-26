"""Unit tests for piping a dump into restic"""

from unittest import mock
import pytest

from restic_compose_backup import restic

pytestmark = pytest.mark.unit


@pytest.fixture
def run_dump(tmp_path):
    """Pipe a dump into a fake restic that saves a snapshot when stdin closes"""
    snapshot = tmp_path / "snapshot"
    fake_restic = ["sh", "-c", 'data=$(cat); printf %s "$data" > "$0"', str(snapshot)]

    def run(stream, exit_code):
        client = mock.Mock()
        client.api.exec_start.return_value = stream
        client.api.exec_inspect.return_value = {"ExitCode": exit_code}
        with (
            mock.patch.object(restic.utils, "docker_client", return_value=client),
            mock.patch.object(restic, "restic", return_value=fake_restic),
        ):
            return restic.backup_from_stdin("repo", "/db.sql", "abc", ["pg_dump"])

    return run, snapshot


def test_complete_dump_is_saved(run_dump):
    run, snapshot = run_dump
    assert run([(b"one ", None), (b"two", b"a warning")], 0) == 0
    assert snapshot.read_text() == "one two"


@pytest.mark.parametrize("exit_code", [1, None])
def test_failed_dump_is_not_saved(run_dump, exit_code):
    run, snapshot = run_dump
    assert run([(b"half a du", b"connection lost")], exit_code) != 0
    assert not snapshot.exists()


def test_interrupted_dump_is_not_saved(run_dump):
    def stream():
        yield b"half a du", None
        raise ConnectionError("docker went away")

    run, snapshot = run_dump
    with pytest.raises(ConnectionError):
        run(stream(), 0)
    assert not snapshot.exists()

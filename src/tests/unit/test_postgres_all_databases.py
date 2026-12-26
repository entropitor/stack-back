"""Every database in a postgres container is backed up"""

from unittest import mock
import pytest

from restic_compose_backup import containers_db
from restic_compose_backup.containers_db import PostgresContainer

pytestmark = pytest.mark.unit


def make_container():
    container = PostgresContainer.__new__(PostgresContainer)
    container._data = {}
    return container


def run_backup(databases, exit_codes):
    container = make_container()
    calls = []

    def fake_backup(repository, filename, container_id, command, environment=None):
        calls.append((str(filename), command[0]))
        assert environment == {"PGPASSWORD": "app"}
        exit_code = exit_codes.get(filename.name, 0)
        if isinstance(exit_code, Exception):
            raise exit_code
        return exit_code

    with (
        mock.patch.object(PostgresContainer, "service_name", "db"),
        mock.patch.object(PostgresContainer, "project_name", "app"),
        mock.patch.object(PostgresContainer, "id", "abc"),
        mock.patch.object(PostgresContainer, "get_config_env", return_value="app"),
        mock.patch.object(PostgresContainer, "list_databases", return_value=databases),
        mock.patch.object(containers_db.restic, "backup_from_stdin", fake_backup),
        mock.patch.object(containers_db, "Config"),
        mock.patch.object(containers_db.config, "include_project_name", "true"),
    ):
        return container.backup(), calls


def test_all_databases_and_roles():
    result, calls = run_backup(["main", "odd/Name x"], {})
    assert result == 0
    assert calls == [
        ("/databases/app/db/%roles.sql", "pg_dumpall"),
        ("/databases/app/db/main.sql", "pg_dump"),
        ("/databases/app/db/odd%2FName x.sql", "pg_dump"),
    ]


@pytest.mark.parametrize("failure", [1, BrokenPipeError()])
def test_one_failure_does_not_stop_the_rest(failure):
    result, calls = run_backup(["a", "b"], {"a.sql": failure})
    assert result == 1
    assert len(calls) == 3


def test_database_name_cannot_collide_with_roles():
    _, calls = run_backup(["%roles"], {})
    assert [path for path, _ in calls] == [
        "/databases/app/db/%roles.sql",
        "/databases/app/db/%25roles.sql",
    ]


def test_database_name_is_not_a_connection_string():
    with mock.patch.object(PostgresContainer, "get_config_env", return_value="app"):
        command = make_container().dump_command("host=x' \\")
    assert command[-1] == "--dbname=dbname='host=x\\' \\\\'"

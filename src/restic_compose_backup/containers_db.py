import logging
from pathlib import Path
from urllib.parse import quote

from restic_compose_backup.containers import Container
from restic_compose_backup.config import config, Config
from restic_compose_backup import (
    commands,
    restic,
)
from restic_compose_backup import utils

logger = logging.getLogger(__name__)

# File name of the roles dump
ROLES = "%roles"


class MariadbContainer(Container):
    container_type = "mariadb"

    def get_credentials(self) -> dict:
        """dict: get credentials for the service"""
        password = self.get_config_env("MARIADB_ROOT_PASSWORD")
        if password is not None:
            username = "root"
        else:
            username = self.get_config_env("MARIADB_USER")
            password = self.get_config_env("MARIADB_PASSWORD")
        return {
            "host": "127.0.0.1",
            "username": username,
            "password": password,
            "port": "3306",
        }

    def ping(self) -> bool:
        """Check the availability of the service"""
        creds = self.get_credentials()

        return (
            commands.ping_mariadb(
                self.id,
                creds["host"],
                creds["port"],
                creds["username"],
                creds["password"],
            )
            == 0
        )

    def dump_command(self) -> list:
        """list: create a dump command restic and use to send data through stdin"""
        creds = self.get_credentials()
        return [
            "mariadb-dump",
            f"--user={creds['username']}",
            "--all-databases",
            "--no-tablespaces",
            "--single-transaction",
            "--order-by-primary",
            "--compact",
            "--force",
        ]

    def backup(self):
        config = Config()
        creds = self.get_credentials()

        return restic.backup_from_stdin(
            config.repository,
            self.backup_destination_path(),
            self.id,
            self.dump_command(),
            environment={"MYSQL_PWD": creds["password"]},
        )

    def backup_destination_path(self) -> str:
        destination = Path("/databases")

        if utils.is_true(config.include_project_name):
            project_name = self.project_name
            if project_name != "":
                destination /= project_name

        destination /= self.service_name
        destination /= "all_databases.sql"

        return destination


class MysqlContainer(Container):
    container_type = "mysql"

    def get_credentials(self) -> dict:
        """dict: get credentials for the service"""
        password = self.get_config_env("MYSQL_ROOT_PASSWORD")
        if password is not None:
            username = "root"
        else:
            username = self.get_config_env("MYSQL_USER")
            password = self.get_config_env("MYSQL_PASSWORD")
        return {
            "host": "127.0.0.1",
            "username": username,
            "password": password,
            "port": "3306",
        }

    def ping(self) -> bool:
        """Check the availability of the service"""
        creds = self.get_credentials()

        return (
            commands.ping_mysql(
                self.id,
                creds["host"],
                creds["port"],
                creds["username"],
                creds["password"],
            )
            == 0
        )

    def dump_command(self) -> list:
        """list: create a dump command restic and use to send data through stdin"""
        creds = self.get_credentials()
        return [
            "mysqldump",
            f"--user={creds['username']}",
            "--all-databases",
            "--no-tablespaces",
            "--single-transaction",
            "--order-by-primary",
            "--compact",
            "--force",
        ]

    def backup(self):
        config = Config()
        creds = self.get_credentials()

        return restic.backup_from_stdin(
            config.repository,
            self.backup_destination_path(),
            self.id,
            self.dump_command(),
            environment={"MYSQL_PWD": creds["password"]},
        )

    def backup_destination_path(self) -> str:
        destination = Path("/databases")

        if utils.is_true(config.include_project_name):
            project_name = self.project_name
            if project_name != "":
                destination /= project_name

        destination /= self.service_name
        destination /= "all_databases.sql"

        return destination


class PostgresContainer(Container):
    container_type = "postgres"

    def get_credentials(self) -> dict:
        """dict: get credentials for the service"""
        return {
            "host": "127.0.0.1",
            "username": self.get_config_env("POSTGRES_USER"),
            "password": self.get_config_env("POSTGRES_PASSWORD"),
            "port": "5432",
            "database": self.get_config_env("POSTGRES_DB"),
        }

    def ping(self) -> bool:
        """Check the availability of the service"""
        creds = self.get_credentials()
        return (
            commands.ping_postgres(
                self.id,
                creds["host"],
                creds["port"],
                creds["username"],
                creds["password"],
            )
            == 0
        )

    def list_databases(self) -> list:
        """list: names of every database that accepts connections"""
        creds = self.get_credentials()
        client = utils.docker_client()
        exit_code, (stdout, stderr) = client.containers.get(self.id).exec_run(
            [
                "psql",
                f"--username={creds['username']}",
                "--dbname=postgres",
                "--no-psqlrc",
                "--tuples-only",
                "--no-align",
                "--command=SELECT datname FROM pg_database "
                "WHERE datallowconn AND NOT datistemplate ORDER BY datname",
            ],
            demux=True,
            environment=self.dump_environment(),
        )
        databases = (stdout or b"").decode().splitlines()
        if exit_code != 0 or not databases:
            raise RuntimeError(
                f"Could not list databases in {self.service_name}: "
                f"{(stderr or b'').decode().strip()}"
            )
        return databases

    def dump_environment(self) -> dict:
        return {"PGPASSWORD": self.get_credentials()["password"] or ""}

    def dump_command(self, database: str) -> list:
        """list: create a dump command restic and use to send data through stdin"""
        # Quoted because pg_dump reads a name like "host=x" as a connection string
        escaped = database.replace("\\", "\\\\").replace("'", "\\'")
        return [
            "pg_dump",
            f"--username={self.get_credentials()['username']}",
            f"--dbname=dbname='{escaped}'",
        ]

    def globals_command(self) -> list:
        """list: dump roles and tablespaces, which pg_dump leaves out"""
        return [
            "pg_dumpall",
            "--globals-only",
            f"--username={self.get_credentials()['username']}",
        ]

    def backup(self):
        """Back up roles and every database, each as its own restic snapshot"""
        jobs = [(ROLES, self.globals_command())]
        # Database names are quoted, so none of them can collide with ROLES
        jobs += [
            (quote(db, safe=" "), self.dump_command(db)) for db in self.list_databases()
        ]
        result = 0
        for name, command in jobs:
            # Carry on after a failure so one bad database can't block the rest
            try:
                exit_code = restic.backup_from_stdin(
                    Config().repository,
                    self.backup_destination_path(name),
                    self.id,
                    command,
                    environment=self.dump_environment(),
                )
            except Exception as ex:
                logger.exception(ex)
                exit_code = 1
            if exit_code != 0:
                logger.error("Failed to back up %s in %s", name, self.service_name)
                result = exit_code
        return result

    def backup_destination_path(self, name: str = None) -> str:
        destination = Path("/databases")

        if utils.is_true(config.include_project_name):
            project_name = self.project_name
            if project_name != "":
                destination /= project_name

        destination /= self.service_name
        if name is None:
            return destination

        return destination / f"{name}.sql"

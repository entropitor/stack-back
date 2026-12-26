"""Unit tests for containers that aren't part of a compose project"""

from unittest import mock
import pytest

from restic_compose_backup import cli
from restic_compose_backup.config import config
from restic_compose_backup.containers import RunningContainers
from . import fixtures
from .conftest import BaseTestCase

pytestmark = pytest.mark.unit

list_containers_func = "restic_compose_backup.utils.list_containers"


class NonComposeContainerTests(BaseTestCase):
    """Tests for containers started with plain docker run"""

    def setUp(self):
        containers = self.createContainers()
        mounts = [{"Source": "/srv/data", "Destination": "/data", "Type": "bind"}]
        labels = {"stack-back.volumes": True}
        containers += [
            {"service": "web", "labels": labels, "mounts": mounts},
            {"service": "plain", "labels": labels, "mounts": mounts},
            {"service": "process", "labels": labels, "mounts": mounts},
        ]
        data = fixtures.containers(containers=containers)()
        for container in data[2:]:
            del container["Config"]["Labels"]["com.docker.compose.service"]
        del data[2]["Config"]["Labels"]["com.docker.compose.project"]
        data[3]["Config"]["Labels"]["stack-back.process-default"] = "True"
        self.plain_name = data[2]["Name"]

        patches = [
            mock.patch(list_containers_func, return_value=data),
            mock.patch.object(config, "include_all_compose_projects", "true"),
            mock.patch.object(cli.restic, "is_initialized", return_value=True),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        self.containers = RunningContainers()

    def test_not_backed_up(self):
        services = [c.service_name for c in self.containers.containers_for_backup()]
        self.assertEqual(services, ["web"])

    def test_status_warns_about_skipped_container_only(self):
        with self.assertLogs(cli.logger, "WARNING") as logs:
            cli.status(config, self.containers)
        self.assertEqual(len(logs.records), 1)
        self.assertIn(f"Skipping {self.plain_name}", logs.output[0])

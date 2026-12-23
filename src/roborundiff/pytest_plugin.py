"""One pytest item per companion snapshot. Never import a user-defined runner."""

import pytest

from . import assert_replay
from .read import SNAPSHOT_SUFFIX


def pytest_addoption(parser):
    parser.addoption(
        "--roborundiff-meta",
        metavar="DIR",
        help="Local metadata for selected RoboTwin snapshots recorded with --meta",
    )


def pytest_collect_file(file_path, parent):
    if file_path.name.endswith(SNAPSHOT_SUFFIX):
        return ReplayFile.from_parent(parent, path=file_path)


class ReplayFile(pytest.File):
    def collect(self):
        yield ReplayItem.from_parent(self, name="replay")


class ReplayItem(pytest.Item):
    def runtest(self):
        name = self.path.name.removesuffix(SNAPSHOT_SUFFIX)
        if name in ("", ".", ".."):
            raise AssertionError("Invalid replay companion name")
        assert_replay(
            self.path.with_name(name),
            snapshot=self.path,
            meta=self.config.getoption("--roborundiff-meta"),
        )

    def repr_failure(self, excinfo, style=None):
        if isinstance(excinfo.value, AssertionError):
            return str(excinfo.value)
        return super().repr_failure(excinfo, style=style)

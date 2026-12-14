"""架构分层与重依赖隔离契约单元测试."""

from __future__ import annotations

import logging
import re
import unittest
from pathlib import Path

from importlinter.cli import lint_imports

REPO_ROOT = Path(__file__).resolve().parent.parent


class TestImportContracts(unittest.TestCase):
    """验证 .importlinter 定义的跨层依赖与纯逻辑隔离契约."""

    def test_import_contracts_are_kept(self) -> None:
        """全部 import-linter 架构契约保持通过且不破坏现有 logger 状态."""
        disabled = {
            logger: logger.disabled
            for logger in logging.root.manager.loggerDict.values()
            if isinstance(logger, logging.Logger)
        }
        try:
            exit_code = lint_imports(
                config_filename=str(REPO_ROOT / ".importlinter"),
                no_cache=True,
            )
            self.assertEqual(exit_code, 0)
        finally:
            for logger, state in disabled.items():
                logger.disabled = state

    def test_pyproject_holds_no_importlinter_section(self) -> None:
        """import-linter 契约仅在 .importlinter 单一事实源维护."""
        pyproject_text = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
        self.assertIsNone(re.search(r"^\s*\[tool\.importlinter\b", pyproject_text, re.MULTILINE))


if __name__ == "__main__":
    unittest.main()

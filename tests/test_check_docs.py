"""文档一致性门禁与 PR 同步提醒工具单元测试."""

from __future__ import annotations

import os
import tempfile
import unittest
from unittest.mock import patch

from tools import check_docs


class TestCheckDocs(unittest.TestCase):
    """tools/check_docs.py 核心校验与 PR diff 提醒测试."""

    def test_repo_docs_pass_all_checks(self) -> None:
        """当前仓库自身全部文档校验零异常且 main 返回 0."""
        repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        self.assertEqual(check_docs.run_all_checks(repo_root), [])
        self.assertEqual(check_docs.main([], repo_root=repo_root), 0)

    def test_missing_readme_and_unlisted_file_detected(self) -> None:
        """目录缺少 README 或源码未被 README 列出时能准确检出."""
        with tempfile.TemporaryDirectory() as tmp:
            infra_dir = os.path.join(tmp, "infra")
            os.makedirs(infra_dir, exist_ok=True)
            with open(os.path.join(tmp, "README.md"), "w", encoding="utf-8") as file_obj:
                file_obj.write("[infra](infra/README.md)\n")
            with open(os.path.join(infra_dir, "README.md"), "w", encoding="utf-8") as file_obj:
                file_obj.write("`alpha.py`\n")
            with open(os.path.join(infra_dir, "alpha.py"), "w", encoding="utf-8") as file_obj:
                file_obj.write("")
            with open(os.path.join(infra_dir, "beta.py"), "w", encoding="utf-8") as file_obj:
                file_obj.write("")

            req_issues = check_docs.check_required_readmes(tmp)
            self.assertTrue(any("rules/README.md" in item for item in req_issues))

            cov_issues = check_docs.check_dir_file_coverage(tmp)
            self.assertEqual(
                cov_issues,
                ["infra/README.md does not list source file: beta.py"],
            )

    def test_stale_tree_entry_detected(self) -> None:
        """目录树代码块中残留已删除文件名时应报错."""
        with tempfile.TemporaryDirectory() as tmp:
            rules_dir = os.path.join(tmp, "rules")
            os.makedirs(rules_dir, exist_ok=True)
            with open(os.path.join(rules_dir, "README.md"), "w", encoding="utf-8") as file_obj:
                file_obj.write("```text\nrules/\n├── live.py\n└── deleted_old.py\n```\n")
            with open(os.path.join(rules_dir, "live.py"), "w", encoding="utf-8") as file_obj:
                file_obj.write("")

            issues = check_docs.check_stale_tree_entries(tmp)
            self.assertEqual(
                issues,
                ["rules/README.md lists nonexistent file in tree: deleted_old.py"],
            )

    def test_broken_relative_link_detected(self) -> None:
        """正文相对死链应报错, 代码块内示例链接应忽略."""
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "README.md"), "w", encoding="utf-8") as file_obj:
                file_obj.write("```markdown\n[ignored](does_not_exist.md)\n```\n[broken](missing_doc.md)\n")
            issues = check_docs.check_relative_links(tmp)
            self.assertEqual(
                issues,
                ["README.md: broken relative link -> missing_doc.md"],
            )

    def test_pr_diff_warnings(self) -> None:
        """变更目录源码未改 README 或变更契约未改 API.md 时生成同步提醒."""
        warn_only = check_docs.collect_doc_sync_warnings(["rules/normal_comm_rule.py", "interfaces/http_server.py"])
        self.assertTrue(any("rules/README.md" in msg for msg in warn_only))
        self.assertTrue(any("interfaces/README.md" in msg for msg in warn_only))
        self.assertTrue(any("API.md" in msg for msg in warn_only))

        synced = check_docs.collect_doc_sync_warnings(["rules/normal_comm_rule.py", "rules/README.md"])
        self.assertEqual(synced, [])

        self.assertEqual(check_docs.collect_doc_sync_warnings(["interfaces/README.md"]), [])
        self.assertEqual(check_docs.collect_doc_sync_warnings([".github/workflows/lint.yml"]), [])

    def test_config_sections_documented_flags_missing(self) -> None:
        """config.yaml 顶层段未出现在 README 文档中时应报错."""
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "config.yaml"), "w", encoding="utf-8") as file_obj:
                file_obj.write("app:\n  port: 5002\nsecret_section:\n  flag: true\n")
            with open(os.path.join(tmp, "README.md"), "w", encoding="utf-8") as file_obj:
                file_obj.write("`app` section\n")
            issues = check_docs.check_config_sections_documented(tmp)
            self.assertEqual(
                issues,
                ["config.yaml top-level section 'secret_section' is undocumented in README files"],
            )

    def test_svg_assets_validation(self) -> None:
        """SVG 校验应拦截 XML 注释、禁用标签、过小字号与 README 漏列."""
        with tempfile.TemporaryDirectory() as tmp:
            assets_dir = os.path.join(tmp, "assets")
            os.makedirs(assets_dir, exist_ok=True)
            with open(os.path.join(assets_dir, "README.md"), "w", encoding="utf-8") as file_obj:
                file_obj.write("- `bad.svg`\n")

            bad_svg = (
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 200">'
                "<script>alert(1)</script>"
                '<text x="20" y="40" font-size="8">too small</text>'
                "</svg>"
            )
            with open(os.path.join(assets_dir, "bad.svg"), "w", encoding="utf-8") as file_obj:
                file_obj.write(bad_svg)
            with open(os.path.join(assets_dir, "unlisted.svg"), "w", encoding="utf-8") as file_obj:
                file_obj.write(
                    '<svg xmlns="http://www.w3.org/2000/svg">'
                    "<!-- comment -->"
                    '<text x="20" y="40" font-size="20">ok</text>'
                    "</svg>"
                )

            svg_issues = check_docs.check_svg_assets(tmp)
            self.assertTrue(any("forbidden SVG tag <script>" in item for item in svg_issues))
            self.assertTrue(any("font-size 8 < 10" in item for item in svg_issues))
            self.assertTrue(any("XML comments are forbidden" in item for item in svg_issues))
            self.assertTrue(any("missing explicit viewBox" in item for item in svg_issues))

            cov_issues = check_docs.check_dir_file_coverage(tmp)
            self.assertIn("assets/README.md does not list SVG asset: unlisted.svg", cov_issues)

    def test_working_tree_doc_sync_helper(self) -> None:
        """工作区 porcelain 解析与本地文档同步提醒应准确覆盖重命名和未跟踪文件."""
        porcelain = (
            " M rules/normal_comm_rule.py\n"
            "?? perception/voice/new_helper.py\n"
            "R  interfaces/old.py -> interfaces/http_server.py\n"
            ' M "命名规范.md"\n'
        )
        parsed = check_docs._parse_porcelain_paths(porcelain)
        self.assertEqual(
            parsed,
            [
                "rules/normal_comm_rule.py",
                "perception/voice/new_helper.py",
                "interfaces/http_server.py",
                "命名规范.md",
            ],
        )
        reminders = check_docs.collect_doc_sync_warnings(parsed)
        self.assertTrue(any("rules/README.md" in msg for msg in reminders))
        self.assertTrue(any("perception/voice/README.md" in msg for msg in reminders))
        self.assertTrue(any("interfaces/README.md" in msg for msg in reminders))
        self.assertTrue(any("API.md" in msg for msg in reminders))

    def test_layered_agents_md_broken_link_detected(self) -> None:
        """子目录分层 AGENTS.md 中的失效相对链接会被 check_relative_links 检出."""
        with tempfile.TemporaryDirectory() as temp_root:
            infra_dir = os.path.join(temp_root, "infra")
            os.makedirs(infra_dir, exist_ok=True)
            with open(os.path.join(temp_root, "AGENTS.md"), "w", encoding="utf-8") as file_obj:
                file_obj.write("[infra](infra/AGENTS.md)\n")
            with open(os.path.join(infra_dir, "AGENTS.md"), "w", encoding="utf-8") as file_obj:
                file_obj.write("[root](../AGENTS.md)\n[missing](../no_such_doc.md)\n")

            link_issues = check_docs.check_relative_links(temp_root)

            self.assertEqual(len(link_issues), 1)
            self.assertIn("infra/AGENTS.md: broken relative link -> ../no_such_doc.md", link_issues[0])

    def test_claude_md_is_symlink_to_agents_md(self) -> None:
        """根目录 CLAUDE.md 始终为指向 AGENTS.md 的相对软链接，避免双份配置漂移."""
        repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        claude_path = os.path.join(repo_root, "CLAUDE.md")

        self.assertTrue(os.path.islink(claude_path))
        self.assertEqual(os.readlink(claude_path), "AGENTS.md")

    def test_event_topics_bidirectional_sync(self) -> None:
        """EventTopic 枚举常量与 API.md 表格须保持双向一致."""
        with tempfile.TemporaryDirectory() as sandbox_root:
            runtime_dir = os.path.join(sandbox_root, "runtime")
            os.makedirs(runtime_dir, exist_ok=True)
            with open(os.path.join(runtime_dir, "event_bus.py"), "w", encoding="utf-8") as file_obj:
                file_obj.write(
                    'class EventTopic:\n    VOICE_KEY_MOMENT = "voice.key_moment"\n    FLOW_STARTED = "flow.started"\n'
                )
            with open(os.path.join(sandbox_root, "API.md"), "w", encoding="utf-8") as file_obj:
                file_obj.write(
                    "| `VOICE_KEY_MOMENT` | `voice.key_moment` | `voice` | `rules` |\n"
                    "| `FLOW_STARTED` | `flow.started` | `rules` | `evaluation` |\n"
                    "| *（非 `EventTopic`）* | `pipeline.start` | `http_server` | `orchestrator` |\n"
                )

            self.assertEqual(check_docs.check_event_topics_documented(sandbox_root), [])

            with open(os.path.join(runtime_dir, "event_bus.py"), "w", encoding="utf-8") as file_obj:
                file_obj.write(
                    "class EventTopic:\n"
                    '    VOICE_KEY_MOMENT = "voice.key_moment"\n'
                    '    NEW_SIGNAL = "voice.new_signal"\n'
                )
            with open(os.path.join(sandbox_root, "API.md"), "w", encoding="utf-8") as file_obj:
                file_obj.write(
                    "| `VOICE_KEY_MOMENT` | `voice.wrong_topic` | `voice` | `rules` |\n"
                    "| `OBSOLETE_EVENT` | `old.event` | `old` | `old` |\n"
                )

            topic_issues = check_docs.check_event_topics_documented(sandbox_root)
            self.assertTrue(any("NEW_SIGNAL" in issue for issue in topic_issues))
            self.assertTrue(any("OBSOLETE_EVENT" in issue for issue in topic_issues))
            self.assertTrue(any("VOICE_KEY_MOMENT" in issue for issue in topic_issues))

    def test_inline_code_paths_detects_missing_and_retired_dirs(self) -> None:
        """反引号内源码路径校验应拦截死路径与退役目录，放行合法及通配产物路径."""
        with tempfile.TemporaryDirectory() as sandbox_root:
            infra_dir = os.path.join(sandbox_root, "infra")
            os.makedirs(infra_dir, exist_ok=True)
            with open(os.path.join(infra_dir, "live.py"), "w", encoding="utf-8") as file_obj:
                file_obj.write("")
            with open(os.path.join(sandbox_root, "README.md"), "w", encoding="utf-8") as file_obj:
                file_obj.write(
                    "Valid: `infra/live.py`, `tests/test_*.py`, `rules/flow_events.json`, `frontend/dist/`.\n"
                    "```text\n"
                    "`core/ignored_in_fence.py`\n"
                    "```\n"
                    "Bad missing: `infra/ghost.py`.\n"
                    "Bad legacy: `modules/voice/segmenters.py` and `core/event_bus.py`.\n"
                )

            path_issues = check_docs.check_inline_code_paths(sandbox_root)
            self.assertEqual(len(path_issues), 3)
            self.assertTrue(any("infra/ghost.py" in issue for issue in path_issues))
            self.assertTrue(any("modules/voice/segmenters.py" in issue for issue in path_issues))
            self.assertTrue(any("core/event_bus.py" in issue for issue in path_issues))
            self.assertFalse(any("ignored_in_fence.py" in issue for issue in path_issues))
            self.assertFalse(any("flow_events.json" in issue for issue in path_issues))

    def test_strict_mode_blocks_without_exemption(self) -> None:
        """PR 与工作区严格模式必须零豁免硬阻断，同步文档后才放行."""
        self.assertFalse(hasattr(check_docs, "has_doc_sync_exemption"))
        self.assertFalse(hasattr(check_docs, "DOC_EXEMPTION_LABEL"))
        self.assertFalse(hasattr(check_docs, "DOC_EXEMPTION_PATTERN"))

        with tempfile.TemporaryDirectory() as sandbox_root:
            with patch.object(
                check_docs,
                "_git_changed_files",
                return_value=["rules/normal_comm_rule.py"],
            ):
                self.assertEqual(
                    check_docs.main(["--pr-diff", "base", "head"], repo_root=sandbox_root),
                    0,
                )
                self.assertEqual(
                    check_docs.main(["--pr-diff", "base", "head", "--strict"], repo_root=sandbox_root),
                    1,
                )

            with patch.object(
                check_docs,
                "_git_changed_files",
                return_value=["rules/normal_comm_rule.py", "rules/README.md"],
            ):
                self.assertEqual(
                    check_docs.main(["--pr-diff", "base", "head", "--strict"], repo_root=sandbox_root),
                    0,
                )

            with patch.object(
                check_docs,
                "_git_working_tree_files",
                return_value=["rules/normal_comm_rule.py"],
            ):
                self.assertEqual(
                    check_docs.main(["--working-tree", "--strict"], repo_root=sandbox_root),
                    1,
                )

    def test_http_routes_bidirectional_sync(self) -> None:
        """interfaces/http_server.py 路由装饰器须与 API.md 路由总览双向一致."""
        with tempfile.TemporaryDirectory() as sandbox_root:
            interfaces_dir = os.path.join(sandbox_root, "interfaces")
            os.makedirs(interfaces_dir, exist_ok=True)
            with open(os.path.join(interfaces_dir, "http_server.py"), "w", encoding="utf-8") as file_obj:
                file_obj.write(
                    "def create_app(app):\n"
                    '    @app.post("/start")\n'
                    "    async def start():\n"
                    "        pass\n"
                    '    @app.get("/status")\n'
                    "    async def status():\n"
                    "        pass\n"
                    '    @app.websocket("/ws/data")\n'
                    "    async def ws_data():\n"
                    "        pass\n"
                )
            with open(os.path.join(sandbox_root, "API.md"), "w", encoding="utf-8") as file_obj:
                file_obj.write(
                    "| # | 方法 | 路径 | 用途 | 幂等 |\n"
                    "|---|---|---|---|---|\n"
                    "| 1 | `POST` | `/start` | 启动 | 是 |\n"
                    "| 2 | `GET` | `/status` | 状态 | 是 |\n"
                    "| 3 | `WS` | `/ws/data` | 通道 | — |\n"
                )

            self.assertEqual(check_docs.check_http_routes_documented(sandbox_root), [])

            with open(os.path.join(interfaces_dir, "http_server.py"), "w", encoding="utf-8") as file_obj:
                file_obj.write(
                    "def create_app(app):\n"
                    '    @app.post("/start")\n'
                    "    async def start():\n"
                    "        pass\n"
                    '    @app.get("/api/new_endpoint")\n'
                    "    async def new_ep():\n"
                    "        pass\n"
                )

            route_issues = check_docs.check_http_routes_documented(sandbox_root)
            self.assertTrue(any("/api/new_endpoint" in issue for issue in route_issues))
            self.assertTrue(any("/status" in issue for issue in route_issues))
            self.assertTrue(any("/ws/data" in issue for issue in route_issues))

    def test_redis_keys_bidirectional_sync(self) -> None:
        """runtime 与 interfaces 的 Redis 键常量须与 API.md 第六节双向一致."""
        with tempfile.TemporaryDirectory() as sandbox_root:
            runtime_dir = os.path.join(sandbox_root, "runtime")
            interfaces_dir = os.path.join(sandbox_root, "interfaces")
            os.makedirs(runtime_dir, exist_ok=True)
            os.makedirs(interfaces_dir, exist_ok=True)

            with open(os.path.join(runtime_dir, "inference_stream.py"), "w", encoding="utf-8") as file_obj:
                file_obj.write('KEY_PROGRESS = "inference:progress"\nKEY_SNAPSHOT = "inference:snapshot"\n')
            with open(os.path.join(runtime_dir, "vis_encoder.py"), "w", encoding="utf-8") as file_obj:
                file_obj.write('KEY_PREFIX = "inference:vis_stream:"\n')
            with open(os.path.join(runtime_dir, "event_bus.py"), "w", encoding="utf-8") as file_obj:
                file_obj.write('class EventBusMiddleware:\n    STREAM_PREFIX = "module:events:"\n')
            with open(os.path.join(interfaces_dir, "http_server.py"), "w", encoding="utf-8") as file_obj:
                file_obj.write(
                    'def start(redis_client):\n    redis_client.set("pipeline:start_signal", "1.0", ex=3600)\n'
                )
            with open(os.path.join(sandbox_root, "API.md"), "w", encoding="utf-8") as file_obj:
                file_obj.write(
                    "| 键名 | 类型 | 字段 / 格式 | 用途 | TTL |\n"
                    "|---|---|---|---|---|\n"
                    "| `inference:progress` | Hash | f | u | 无 |\n"
                    "| `inference:snapshot` | Hash | f | u | 无 |\n"
                    "| `inference:vis_stream:{front\\|pop}` | Stream | f | u | 无 |\n"
                    "| `pipeline:start_signal` | String | f | u | 3600s |\n"
                    "| `module:events:{topic}` | Stream | f | u | 无 |\n"
                )

            self.assertEqual(check_docs.check_redis_keys_documented(sandbox_root), [])

            with open(os.path.join(runtime_dir, "inference_stream.py"), "w", encoding="utf-8") as file_obj:
                file_obj.write('KEY_PROGRESS = "inference:progress"\nKEY_NEW = "inference:new_key"\n')

            redis_issues = check_docs.check_redis_keys_documented(sandbox_root)
            self.assertTrue(any("inference:new_key" in issue for issue in redis_issues))
            self.assertTrue(any("inference:snapshot" in issue for issue in redis_issues))


if __name__ == "__main__":
    unittest.main()

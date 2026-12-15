"""Check repository documentation completeness, file coverage, and relative links."""

from __future__ import annotations

import argparse
import ast
import os
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from collections.abc import Sequence

import yaml

MIN_SVG_FONT_SIZE: float = 10.0
FORBIDDEN_SVG_TAGS: set[str] = {"foreignobject", "script", "link"}

RETIRED_LEGACY_DIRS: tuple[str, ...] = ("core", "modules", "web")
MANAGED_TOP_LEVEL_DIRS: tuple[str, ...] = (
    "infra",
    "runtime",
    "perception",
    "rules",
    "evaluation",
    "interfaces",
    "orchestrator",
    "tools",
    "tests",
    "frontend",
    "assets",
)
INLINE_CODE_PATH_EXTENSIONS: tuple[str, ...] = (".py", ".ts", ".vue", ".css", ".svg", ".md")

MANAGED_PY_DIRS: tuple[str, ...] = (
    "infra",
    "runtime",
    "perception",
    "perception/tracker",
    "perception/gaze",
    "perception/identity",
    "perception/behavior",
    "perception/voice",
    "rules",
    "evaluation",
    "interfaces",
    "orchestrator",
    "tools",
    "tests",
    "tests/integration",
)

MANAGED_ALL_DIRS: tuple[str, ...] = MANAGED_PY_DIRS + ("frontend", "assets")

TRACKED_ROOT_DOCS: tuple[str, ...] = (
    "README.md",
    "API.md",
    "命名规范.md",
    "AGENTS.md",
    "CLAUDE.md",
)

SKIP_WALK_DIRS: set[str] = {
    ".git",
    "node_modules",
    "dist",
    "build",
    "__pycache__",
    ".ruff_cache",
    ".import_linter_cache",
}

TREE_FILE_EXTENSIONS: tuple[str, ...] = (
    ".py",
    ".ts",
    ".vue",
    ".css",
    ".js",
    ".mjs",
    ".html",
    ".json",
    ".svg",
)


def _read_text(path: str) -> str:
    with open(path, encoding="utf-8") as file_obj:
        return file_obj.read()


def check_required_readmes(repo_root: str) -> list[str]:
    """Verify every managed directory has a README.md linked from root README.md.

    Args:
        repo_root: Repository root directory.

    Returns:
        List of violation messages.
    """
    issues: list[str] = []
    root_readme_path = os.path.join(repo_root, "README.md")
    if not os.path.isfile(root_readme_path):
        return ["Missing root README.md"]
    root_text = _read_text(root_readme_path)

    for rel_dir in MANAGED_ALL_DIRS:
        readme_rel = f"{rel_dir}/README.md"
        readme_abs = os.path.join(repo_root, readme_rel)
        if not os.path.isfile(readme_abs):
            issues.append(f"Missing directory documentation: {readme_rel}")
            continue
        if readme_rel not in root_text:
            issues.append(f"Root README.md missing link to {readme_rel}")
    return issues


def check_dir_file_coverage(repo_root: str) -> list[str]:
    """Verify every source file in managed directories is documented in its README.

    Args:
        repo_root: Repository root directory.

    Returns:
        List of violation messages.
    """
    issues: list[str] = []
    for rel_dir in MANAGED_PY_DIRS:
        dir_abs = os.path.join(repo_root, rel_dir)
        readme_abs = os.path.join(dir_abs, "README.md")
        if not os.path.isdir(dir_abs) or not os.path.isfile(readme_abs):
            continue
        readme_text = _read_text(readme_abs)
        for filename in sorted(os.listdir(dir_abs)):
            if filename.endswith(".py") and filename not in readme_text:
                issues.append(f"{rel_dir}/README.md does not list source file: {filename}")

    fe_readme_abs = os.path.join(repo_root, "frontend", "README.md")
    fe_src_abs = os.path.join(repo_root, "frontend", "src")
    if os.path.isfile(fe_readme_abs) and os.path.isdir(fe_src_abs):
        fe_text = _read_text(fe_readme_abs)
        for dirpath, dirnames, filenames in os.walk(fe_src_abs):
            dirnames[:] = sorted(dirname for dirname in dirnames if dirname not in SKIP_WALK_DIRS)
            for filename in sorted(filenames):
                if filename.endswith((".ts", ".vue", ".css")):
                    if filename not in fe_text:
                        rel_file = os.path.relpath(os.path.join(dirpath, filename), repo_root).replace(os.sep, "/")
                        issues.append(f"frontend/README.md does not list source file: {rel_file}")

    assets_dir = os.path.join(repo_root, "assets")
    assets_readme = os.path.join(assets_dir, "README.md")
    if os.path.isdir(assets_dir) and os.path.isfile(assets_readme):
        assets_text = _read_text(assets_readme)
        for filename in sorted(os.listdir(assets_dir)):
            if filename.endswith(".svg") and filename not in assets_text:
                issues.append(f"assets/README.md does not list SVG asset: {filename}")
    return issues


def _collect_existing_filenames(dir_abs: str) -> set[str]:
    names: set[str] = set()
    for _dirpath, dirnames, filenames in os.walk(dir_abs):
        dirnames[:] = [dirname for dirname in dirnames if dirname not in SKIP_WALK_DIRS]
        for filename in filenames:
            names.add(filename)
    return names


def check_stale_tree_entries(repo_root: str) -> list[str]:
    """Verify filenames listed in directory-tree blocks still exist on disk.

    Args:
        repo_root: Repository root directory.

    Returns:
        List of violation messages.
    """
    issues: list[str] = []
    tree_line_pattern = re.compile(r"(?:├──|└──)\s+([^\s#]+)")
    code_block_pattern = re.compile(r"```text\r?\n([\s\S]*?)```")

    for rel_dir in MANAGED_ALL_DIRS:
        dir_abs = os.path.join(repo_root, rel_dir)
        readme_abs = os.path.join(dir_abs, "README.md")
        if not os.path.isdir(dir_abs) or not os.path.isfile(readme_abs):
            continue
        existing = _collect_existing_filenames(dir_abs)
        readme_text = _read_text(readme_abs)
        for block_match in code_block_pattern.finditer(readme_text):
            for line in block_match.group(1).splitlines():
                entry_match = tree_line_pattern.search(line)
                if not entry_match:
                    continue
                token = entry_match.group(1).strip().rstrip("/")
                if token.endswith(TREE_FILE_EXTENSIONS) and token not in existing:
                    issues.append(f"{rel_dir}/README.md lists nonexistent file in tree: {token}")
    return issues


def _collect_doc_paths(repo_root: str) -> list[str]:
    doc_rel_paths: list[str] = [
        rel_path for rel_path in TRACKED_ROOT_DOCS if os.path.isfile(os.path.join(repo_root, rel_path))
    ]
    for rel_dir in MANAGED_ALL_DIRS:
        for filename in ("README.md", "AGENTS.md"):
            doc_rel = f"{rel_dir}/{filename}"
            if os.path.isfile(os.path.join(repo_root, doc_rel)):
                doc_rel_paths.append(doc_rel)
    return doc_rel_paths


def check_relative_links(repo_root: str) -> list[str]:
    """Verify all relative Markdown links across root and directory docs resolve.

    Args:
        repo_root: Repository root directory.

    Returns:
        List of violation messages.
    """
    issues: list[str] = []
    doc_rel_paths = _collect_doc_paths(repo_root)

    link_pattern = re.compile(r"\[[^\]]+\]\(([^)]+)\)")
    fence_pattern = re.compile(r"```[\s\S]*?```")

    for doc_rel in doc_rel_paths:
        doc_abs = os.path.join(repo_root, doc_rel)
        base_dir = os.path.dirname(doc_abs)
        text = fence_pattern.sub("", _read_text(doc_abs))
        for match in link_pattern.finditer(text):
            raw_target = match.group(1).split("#", 1)[0].strip()
            if not raw_target or raw_target.startswith(("http://", "https://", "mailto:")):
                continue
            resolved = os.path.normpath(os.path.join(base_dir, raw_target))
            if not os.path.exists(resolved):
                issues.append(f"{doc_rel}: broken relative link -> {raw_target}")
    return issues


def _extract_str_constants(stmts: Sequence[ast.stmt]) -> dict[str, str]:
    constants: dict[str, str] = {}
    for stmt in stmts:
        target_name: str | None = None
        value_node: ast.expr | None = None
        if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 and isinstance(stmt.targets[0], ast.Name):
            target_name = stmt.targets[0].id
            value_node = stmt.value
        elif isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name):
            target_name = stmt.target.id
            value_node = stmt.value
        if (
            target_name
            and re.fullmatch(r"[A-Z][A-Z0-9_]+", target_name)
            and isinstance(value_node, ast.Constant)
            and isinstance(value_node.value, str)
        ):
            constants[target_name] = value_node.value
    return constants


def check_event_topics_documented(repo_root: str) -> list[str]:
    """Verify EventTopic constants in runtime/event_bus.py stay in bidirectional sync with API.md.

    Args:
        repo_root: Repository root directory.

    Returns:
        List of violation messages.
    """
    event_bus_path = os.path.join(repo_root, "runtime", "event_bus.py")
    api_doc_path = os.path.join(repo_root, "API.md")
    if not os.path.isfile(event_bus_path) or not os.path.isfile(api_doc_path):
        return []

    tree = ast.parse(_read_text(event_bus_path), filename=event_bus_path)
    code_topics: dict[str, str] = {}
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == "EventTopic":
            code_topics.update(_extract_str_constants(node.body))

    if not code_topics:
        return []

    topic_row_pattern = re.compile(r"^\|\s*`([A-Z][A-Z0-9_]+)`\s*\|\s*`([a-z0-9_.]+)`\s*\|", re.MULTILINE)
    doc_topics: dict[str, str] = {
        match.group(1): match.group(2) for match in topic_row_pattern.finditer(_read_text(api_doc_path))
    }

    issues: list[str] = []
    for const_name, topic_value in sorted(code_topics.items()):
        if const_name not in doc_topics:
            issues.append(f"EventTopic.{const_name} ({topic_value}) is missing from API.md")
        elif doc_topics[const_name] != topic_value:
            issues.append(
                f"API.md topic mismatch for EventTopic.{const_name}: "
                f"doc={doc_topics[const_name]!r}, code={topic_value!r}"
            )
    for const_name in sorted(doc_topics):
        if const_name not in code_topics:
            issues.append(f"API.md documents nonexistent EventTopic.{const_name}")
    return issues


def check_http_routes_documented(repo_root: str) -> list[str]:
    """Verify FastAPI HTTP/WS routes in interfaces/http_server.py stay synced with API.md.

    Args:
        repo_root: Repository root directory.

    Returns:
        List of violation messages.
    """
    http_server_path = os.path.join(repo_root, "interfaces", "http_server.py")
    api_doc_path = os.path.join(repo_root, "API.md")
    if not os.path.isfile(http_server_path) or not os.path.isfile(api_doc_path):
        return []

    tree = ast.parse(_read_text(http_server_path), filename=http_server_path)
    route_methods = {"get", "post", "put", "delete", "patch", "websocket"}
    code_routes: set[tuple[str, str]] = set()
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for decorator in node.decorator_list:
            if (
                isinstance(decorator, ast.Call)
                and isinstance(decorator.func, ast.Attribute)
                and decorator.func.attr in route_methods
                and decorator.args
                and isinstance(decorator.args[0], ast.Constant)
                and isinstance(decorator.args[0].value, str)
                and decorator.args[0].value.startswith("/")
            ):
                method_label = "WS" if decorator.func.attr == "websocket" else decorator.func.attr.upper()
                code_routes.add((method_label, decorator.args[0].value))

    if not code_routes:
        return []

    route_row_pattern = re.compile(
        r"^\|\s*\d+\s*\|\s*`(GET|POST|PUT|DELETE|PATCH|WS)`\s*\|\s*`(/[^`]+)`\s*\|",
        re.MULTILINE,
    )
    doc_routes: set[tuple[str, str]] = {
        (match.group(1), match.group(2)) for match in route_row_pattern.finditer(_read_text(api_doc_path))
    }

    issues: list[str] = []
    for method_label, route_path in sorted(code_routes - doc_routes):
        issues.append(f"HTTP/WS route `{method_label} {route_path}` is missing from API.md")
    for method_label, route_path in sorted(doc_routes - code_routes):
        issues.append(f"API.md documents nonexistent route `{method_label} {route_path}`")
    return issues


def check_redis_keys_documented(repo_root: str) -> list[str]:
    """Verify Redis key constants and prefixes stay in bidirectional sync with API.md.

    Args:
        repo_root: Repository root directory.

    Returns:
        List of violation messages.
    """
    api_doc_path = os.path.join(repo_root, "API.md")
    if not os.path.isfile(api_doc_path):
        return []

    code_keys: set[str] = set()
    stream_path = os.path.join(repo_root, "runtime", "inference_stream.py")
    if os.path.isfile(stream_path):
        stream_tree = ast.parse(_read_text(stream_path), filename=stream_path)
        for name, key_value in _extract_str_constants(stream_tree.body).items():
            if name.startswith("KEY_"):
                code_keys.add(key_value)

    vis_path = os.path.join(repo_root, "runtime", "vis_encoder.py")
    if os.path.isfile(vis_path):
        vis_tree = ast.parse(_read_text(vis_path), filename=vis_path)
        vis_constants = _extract_str_constants(vis_tree.body)
        if "KEY_PREFIX" in vis_constants:
            code_keys.add(vis_constants["KEY_PREFIX"])

    bus_path = os.path.join(repo_root, "runtime", "event_bus.py")
    if os.path.isfile(bus_path):
        bus_tree = ast.parse(_read_text(bus_path), filename=bus_path)
        for node in bus_tree.body:
            if isinstance(node, ast.ClassDef) and node.name == "EventBusMiddleware":
                bus_constants = _extract_str_constants(node.body)
                if "STREAM_PREFIX" in bus_constants:
                    code_keys.add(bus_constants["STREAM_PREFIX"])

    http_path = os.path.join(repo_root, "interfaces", "http_server.py")
    if os.path.isfile(http_path):
        http_tree = ast.parse(_read_text(http_path), filename=http_path)
        for node in ast.walk(http_tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "set"
                and node.args
                and isinstance(node.args[0], ast.Constant)
                and isinstance(node.args[0].value, str)
                and ":" in node.args[0].value
            ):
                code_keys.add(node.args[0].value)

    if not code_keys:
        return []

    redis_row_pattern = re.compile(
        r"^\|\s*`([a-z0-9_:{}\\|]+)`\s*\|\s*(Hash|Stream|String|List|Set|ZSet)\s*\|",
        re.MULTILINE,
    )
    doc_keys: set[str] = {
        re.sub(r"\{[^}]+\}$", "", match.group(1).replace("\\|", "|"))
        for match in redis_row_pattern.finditer(_read_text(api_doc_path))
    }

    issues: list[str] = []
    for key_name in sorted(code_keys - doc_keys):
        issues.append(f"Redis key/prefix `{key_name}` is missing from API.md")
    for key_name in sorted(doc_keys - code_keys):
        issues.append(f"API.md documents nonexistent Redis key/prefix `{key_name}`")
    return issues


def check_inline_code_paths(repo_root: str) -> list[str]:
    """Verify inline code paths in docs exist and do not reference retired legacy directories.

    Args:
        repo_root: Repository root directory.

    Returns:
        List of violation messages.
    """
    issues: list[str] = []
    doc_rel_paths = _collect_doc_paths(repo_root)
    fence_pattern = re.compile(r"```[\s\S]*?```")
    inline_code_pattern = re.compile(r"`([^`\r\n]+)`")
    retired_prefixes = tuple(f"{dirname}/" for dirname in RETIRED_LEGACY_DIRS)
    managed_prefixes = tuple(f"{dirname}/" for dirname in MANAGED_TOP_LEVEL_DIRS)

    for doc_rel in doc_rel_paths:
        text = fence_pattern.sub("", _read_text(os.path.join(repo_root, doc_rel)))
        for match in inline_code_pattern.finditer(text):
            raw_token = match.group(1).strip()
            candidate = raw_token.split("#", 1)[0].strip()
            if not candidate or any(marker in candidate for marker in ("*", "{", "}", "<", ">", "...", " ")):
                continue
            if candidate.startswith(retired_prefixes):
                issues.append(f"{doc_rel}: retired legacy directory reference -> {raw_token}")
                continue
            if candidate.startswith(managed_prefixes) and candidate.endswith(INLINE_CODE_PATH_EXTENSIONS):
                target_abs = os.path.normpath(os.path.join(repo_root, candidate))
                if not os.path.exists(target_abs):
                    issues.append(f"{doc_rel}: nonexistent code/doc path reference -> {raw_token}")
    return issues


def check_config_sections_documented(repo_root: str) -> list[str]:
    """Verify every top-level section in config.yaml is documented.

    Args:
        repo_root: Repository root directory.

    Returns:
        List of violation messages.
    """
    config_path = os.path.join(repo_root, "config.yaml")
    if not os.path.isfile(config_path):
        return []
    parsed = yaml.safe_load(_read_text(config_path))
    if not isinstance(parsed, dict):
        return []

    corpus_parts: list[str] = []
    root_readme = os.path.join(repo_root, "README.md")
    if os.path.isfile(root_readme):
        corpus_parts.append(_read_text(root_readme))
    for rel_dir in MANAGED_ALL_DIRS:
        readme_path = os.path.join(repo_root, rel_dir, "README.md")
        if os.path.isfile(readme_path):
            corpus_parts.append(_read_text(readme_path))
    corpus = "\n".join(corpus_parts)

    issues: list[str] = []
    for section in sorted(parsed.keys()):
        if str(section) not in corpus:
            issues.append(f"config.yaml top-level section {section!r} is undocumented in README files")
    return issues


def _parse_svg_font_size(raw_value: str | None) -> float | None:
    if raw_value is None:
        return None
    matched = re.match(r"^\s*([0-9]+(?:\.[0-9]+)?)", raw_value)
    if not matched:
        return None
    return float(matched.group(1))


def _check_svg_element_tree(
    element: ET.Element,
    svg_rel: str,
    inherited_font_size: float | None,
    issues: list[str],
) -> None:
    tag = element.tag.split("}")[-1].lower()
    if tag in FORBIDDEN_SVG_TAGS:
        issues.append(f"{svg_rel}: forbidden SVG tag <{tag}>")

    parsed_size = _parse_svg_font_size(element.attrib.get("font-size"))
    current_size = parsed_size if parsed_size is not None else inherited_font_size

    if tag == "text":
        text_content = "".join(element.itertext()).strip()
        if text_content:
            if current_size is None:
                issues.append(f"{svg_rel}: <text> missing explicit font-size ({text_content[:24]})")
            elif current_size < MIN_SVG_FONT_SIZE:
                issues.append(f"{svg_rel}: font-size {current_size:g} < {MIN_SVG_FONT_SIZE:g} ({text_content[:24]})")

    for child in element:
        _check_svg_element_tree(child, svg_rel, current_size, issues)


def check_svg_assets(repo_root: str) -> list[str]:
    """Verify SVG diagrams under assets/ satisfy XML, hygiene, and readability rules.

    Args:
        repo_root: Repository root directory.

    Returns:
        List of violation messages.
    """
    assets_dir = os.path.join(repo_root, "assets")
    if not os.path.isdir(assets_dir):
        return []

    issues: list[str] = []
    for filename in sorted(os.listdir(assets_dir)):
        if not filename.endswith(".svg"):
            continue
        svg_rel = f"assets/{filename}"
        svg_abs = os.path.join(assets_dir, filename)
        raw_text = _read_text(svg_abs)

        if "<!--" in raw_text:
            issues.append(f"{svg_rel}: XML comments are forbidden")
        if "@import" in raw_text:
            issues.append(f"{svg_rel}: external @import rules are forbidden")

        try:
            root = ET.fromstring(raw_text)
        except ET.ParseError as exc:
            issues.append(f"{svg_rel}: invalid XML ({exc})")
            continue

        if not root.attrib.get("viewBox", "").strip():
            issues.append(f"{svg_rel}: missing explicit viewBox attribute")

        root_font_size = _parse_svg_font_size(root.attrib.get("font-size"))
        _check_svg_element_tree(root, svg_rel, root_font_size, issues)

    return issues


def run_all_checks(repo_root: str) -> list[str]:
    """Run all deterministic documentation consistency checks.

    Args:
        repo_root: Repository root directory.

    Returns:
        Combined list of all violation messages.
    """
    issues: list[str] = []
    issues.extend(check_required_readmes(repo_root))
    issues.extend(check_dir_file_coverage(repo_root))
    issues.extend(check_stale_tree_entries(repo_root))
    issues.extend(check_relative_links(repo_root))
    issues.extend(check_config_sections_documented(repo_root))
    issues.extend(check_event_topics_documented(repo_root))
    issues.extend(check_http_routes_documented(repo_root))
    issues.extend(check_redis_keys_documented(repo_root))
    issues.extend(check_inline_code_paths(repo_root))
    issues.extend(check_svg_assets(repo_root))
    return issues


def collect_doc_sync_warnings(changed_files: Sequence[str]) -> list[str]:
    """Compute non-blocking doc-sync reminders from a list of changed paths.

    Args:
        changed_files: Repository-relative paths modified in a PR/diff.

    Returns:
        Human-readable reminder messages for directories/contracts needing review.
    """
    normalized = {path.replace("\\", "/").removeprefix("./") for path in changed_files if path}
    warnings: list[str] = []

    dirs_by_specificity = sorted(MANAGED_ALL_DIRS, key=lambda item: len(item), reverse=True)
    touched_dirs: set[str] = set()
    for rel_path in normalized:
        for rel_dir in dirs_by_specificity:
            prefix = f"{rel_dir}/"
            if rel_path.startswith(prefix) and rel_path != f"{rel_dir}/README.md":
                if any(
                    sub != rel_dir and sub.startswith(prefix) and rel_path.startswith(f"{sub}/")
                    for sub in MANAGED_ALL_DIRS
                ):
                    continue
                touched_dirs.add(rel_dir)
                break

    for rel_dir in sorted(touched_dirs):
        readme_rel = f"{rel_dir}/README.md"
        if readme_rel not in normalized:
            warnings.append(f"Changed files under {rel_dir}/ without updating {readme_rel}; verify docs stay in sync.")

    api_dir_prefixes = ("interfaces/", "frontend/src/api/")
    api_exact_files = (
        "runtime/event_bus.py",
        "runtime/inference_stream.py",
        "runtime/inference_sync.py",
        "config.yaml",
    )
    api_touched = any(
        (
            not rel_path.endswith(".md")
            and (rel_path in api_exact_files or any(rel_path.startswith(prefix) for prefix in api_dir_prefixes))
        )
        for rel_path in normalized
    )
    if api_touched and "API.md" not in normalized:
        warnings.append("Changed API/event/config files without updating API.md; verify contract changes if any.")

    return warnings


def _git_changed_files(repo_root: str, base_ref: str, head_ref: str) -> list[str]:
    diff_proc = subprocess.run(
        ["git", "-c", "core.quotePath=false", "diff", "--name-only", f"{base_ref}...{head_ref}"],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )
    if diff_proc.returncode != 0:
        fallback = subprocess.run(
            ["git", "-c", "core.quotePath=false", "diff", "--name-only", base_ref, head_ref],
            cwd=repo_root,
            capture_output=True,
            text=True,
            check=False,
        )
        if fallback.returncode != 0:
            return []
        return [line.strip() for line in fallback.stdout.splitlines() if line.strip()]
    return [line.strip() for line in diff_proc.stdout.splitlines() if line.strip()]


def _parse_porcelain_paths(porcelain_output: str) -> list[str]:
    paths: list[str] = []
    for raw_line in porcelain_output.splitlines():
        if len(raw_line) < 4:
            continue
        entry = raw_line[3:].strip()
        if " -> " in entry:
            entry = entry.split(" -> ", 1)[1].strip()
        if entry.startswith('"') and entry.endswith('"') and len(entry) >= 2:
            entry = entry[1:-1]
        if entry:
            paths.append(entry)
    return paths


def _git_working_tree_files(repo_root: str) -> list[str]:
    status_proc = subprocess.run(
        ["git", "-c", "core.quotePath=false", "status", "--porcelain"],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )
    if status_proc.returncode != 0:
        return []
    return _parse_porcelain_paths(status_proc.stdout)


def main(argv: Sequence[str] | None = None, repo_root: str | None = None) -> int:
    """CLI entrypoint for documentation consistency check and sync reminders.

    Args:
        argv: Optional CLI argument list.
        repo_root: Optional repository root directory.

    Returns:
        Exit code `0` on success, `1` when blocking documentation violations exist.
    """
    parser = argparse.ArgumentParser(description="Check repository documentation consistency")
    parser.add_argument(
        "--pr-diff",
        nargs=2,
        metavar=("BASE", "HEAD"),
        help="Emit non-blocking sync reminders for git diff BASE...HEAD",
    )
    parser.add_argument(
        "--working-tree",
        action="store_true",
        help="Emit doc-sync reminders for current uncommitted git working-tree changes",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Fail unconditionally with exit code 1 when modified directories/contracts lack doc updates",
    )
    args = parser.parse_args(argv)
    resolved_root = repo_root or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

    if args.pr_diff:
        changed = _git_changed_files(resolved_root, args.pr_diff[0], args.pr_diff[1])
        warnings = collect_doc_sync_warnings(changed)
        if not warnings:
            print("PR doc-sync check: no missing doc reminders.")
            return 0
        if args.strict:
            for warning in warnings:
                print(f"::error::{warning}")
            print("::error::Doc sync gate blocked this PR. Update the corresponding README.md / API.md.")
            return 1
        for warning in warnings:
            print(f"::warning::{warning}")
        return 0

    if args.working_tree:
        changed = _git_working_tree_files(resolved_root)
        warnings = collect_doc_sync_warnings(changed)
        if not warnings:
            print("Working-tree doc-sync check: no missing doc reminders.")
            return 0
        if args.strict:
            for warning in warnings:
                print(f"DOC SYNC ERROR: {warning}")
            return 1
        for warning in warnings:
            print(f"DOC SYNC REMINDER: {warning}")
        return 0

    issues = run_all_checks(resolved_root)
    if issues:
        for issue in issues:
            print(f"DOC CHECK FAILED: {issue}")
        print(f"Failed: found {len(issues)} documentation issue(s).")
        return 1

    print(f"Checked {len(MANAGED_ALL_DIRS)} directory READMEs and {len(TRACKED_ROOT_DOCS)} root docs: 0 issues.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

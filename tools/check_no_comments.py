"""Check that no ordinary comments remain in repository code or config files."""

from __future__ import annotations

import ast
import io
import os
import re
import sys
import tokenize

SKIP_DIRS = {
    ".git",
    "node_modules",
    "dist",
    "build",
    "__pycache__",
    ".ruff_cache",
    ".import_linter_cache",
    ".venv",
    "venv",
    "env",
    "data",
    "models",
    "logs",
    "Outputs",
    "outputs",
}

Violation = tuple[int, str, str]


def _snippet(text: str, max_len: int = 80) -> str:
    single = " ".join(text.strip().splitlines())
    if len(single) > max_len:
        return single[: max_len - 3] + "..."
    return single


_DOCSTRING_OWNERS = (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)


def _collect_bare_strings(node: ast.AST, violations: list[Violation]) -> None:
    """Recursively collect standalone string expressions outside valid docstring slots.

    Args:
        node: Current AST node being inspected.
        violations: Accumulator list receiving `(line, kind, snippet)` tuples.
    """
    for field_name, field_value in ast.iter_fields(node):
        if isinstance(field_value, list):
            for idx, child in enumerate(field_value):
                if not isinstance(child, ast.AST):
                    continue
                if (
                    isinstance(child, ast.Expr)
                    and isinstance(child.value, ast.Constant)
                    and isinstance(child.value.value, str)
                ):
                    is_valid_docstring = field_name == "body" and idx == 0 and isinstance(node, _DOCSTRING_OWNERS)
                    if not is_valid_docstring:
                        violations.append((child.lineno, "python-bare-string", _snippet(child.value.value)))
                _collect_bare_strings(child, violations)
        elif isinstance(field_value, ast.AST):
            _collect_bare_strings(field_value, violations)


def _check_python_bare_strings(raw: bytes) -> list[Violation]:
    """Return violations for standalone string expressions that are not docstrings.

    Args:
        raw: Raw UTF-8 bytes of the Python source file.

    Returns:
        List of `(line, kind, snippet)` tuples for non-docstring bare strings.
    """
    try:
        syntax_tree = ast.parse(raw)
    except SyntaxError:
        return []

    violations: list[Violation] = []
    _collect_bare_strings(syntax_tree, violations)
    return violations


def check_python(raw: bytes) -> list[Violation]:
    """Return violations for Python `#` comments and non-docstring bare strings.

    Args:
        raw: Raw UTF-8 bytes of the Python source file.

    Returns:
        Sorted list of `(line, kind, snippet)` tuples.
    """
    violations: list[Violation] = []
    try:
        for tok in tokenize.tokenize(io.BytesIO(raw).readline):
            if tok.type == tokenize.COMMENT:
                violations.append((tok.start[0], "python-comment", _snippet(tok.string)))
    except tokenize.TokenError:
        pass

    violations.extend(_check_python_bare_strings(raw))
    violations.sort(key=lambda item: (item[0], item[1]))
    return violations


def check_js_ts(text: str, is_dts: bool = False) -> list[Violation]:
    """Return violations for `//` or non-JSDoc `/* ... */` comments in JS/TS.

    Args:
        text: JS or TS source text.
        is_dts: Whether the source belongs to a `.d.ts` declaration file.

    Returns:
        List of `(line, kind, snippet)` tuples.
    """
    violations: list[Violation] = []
    length = len(text)
    i = 0
    line = 1
    brace_stack: list[dict] = []
    expect_regex = True

    regex_keywords = {
        "return",
        "throw",
        "case",
        "delete",
        "void",
        "typeof",
        "instanceof",
        "in",
        "of",
        "new",
        "else",
        "yield",
        "await",
        "export",
        "default",
    }

    def _update_expect_regex(ch: str, ident: str = "") -> bool:
        if ident in regex_keywords:
            return True
        if ident:
            return False
        return ch in "(=[!,;:?{+-*/%&|^~<>"

    while i < length:
        ch = text[i]
        if brace_stack and brace_stack[-1]["mode"] == "tpl":
            if ch == "\\" and i + 1 < length:
                line += text[i : i + 2].count("\n")
                i += 2
                continue
            if ch == "`":
                brace_stack.pop()
                i += 1
                expect_regex = False
                continue
            if ch == "$" and i + 1 < length and text[i + 1] == "{":
                brace_stack.append({"mode": "expr", "depth": 1})
                i += 2
                expect_regex = True
                continue
            if ch == "\n":
                line += 1
            i += 1
            continue

        if ch in " \t\r\n":
            if ch == "\n":
                line += 1
            i += 1
            continue

        if ch in ("'", '"'):
            quote_char = ch
            i += 1
            while i < length:
                if text[i] == "\\" and i + 1 < length:
                    line += text[i : i + 2].count("\n")
                    i += 2
                elif text[i] == quote_char:
                    i += 1
                    break
                else:
                    if text[i] == "\n":
                        line += 1
                    i += 1
            expect_regex = False
            continue

        if ch == "`":
            brace_stack.append({"mode": "tpl"})
            i += 1
            continue

        if ch == "/" and i + 1 < length:
            nxt = text[i + 1]
            if nxt == "/":
                end = text.find("\n", i)
                end_idx = length if end == -1 else end
                comment_text = text[i:end_idx]
                if not (is_dts and comment_text.startswith("/// <reference ")):
                    violations.append((line, "js-line-comment", _snippet(comment_text)))
                i = end_idx
                continue
            if nxt == "*":
                end = text.find("*/", i + 2)
                end_idx = length if end == -1 else end + 2
                block = text[i:end_idx]
                if not (block.startswith("/**") and block != "/**/"):
                    violations.append((line, "js-block-comment", _snippet(block)))
                line += block.count("\n")
                i = end_idx
                continue
            if expect_regex:
                i += 1
                in_cls = False
                while i < length:
                    rc = text[i]
                    if rc == "\\" and i + 1 < length:
                        i += 2
                    elif rc == "[":
                        in_cls = True
                        i += 1
                    elif rc == "]":
                        in_cls = False
                        i += 1
                    elif rc == "/" and not in_cls:
                        i += 1
                        while i < length and text[i].isalpha():
                            i += 1
                        break
                    elif rc == "\n":
                        break
                    else:
                        i += 1
                expect_regex = False
                continue

        if brace_stack and brace_stack[-1]["mode"] == "expr":
            if ch == "{":
                brace_stack[-1]["depth"] += 1
                i += 1
                expect_regex = True
                continue
            if ch == "}":
                brace_stack[-1]["depth"] -= 1
                i += 1
                if brace_stack[-1]["depth"] == 0:
                    brace_stack.pop()
                else:
                    expect_regex = False
                continue

        if ch.isalpha() or ch in "_$":
            j = i + 1
            while j < length and (text[j].isalnum() or text[j] in "_$"):
                j += 1
            ident = text[i:j]
            expect_regex = _update_expect_regex("", ident)
            i = j
            continue

        if ch.isdigit():
            j = i + 1
            while j < length and (text[j].isalnum() or text[j] in "._"):
                j += 1
            expect_regex = False
            i = j
            continue

        if ch in ")]}":
            expect_regex = False
        else:
            expect_regex = _update_expect_regex(ch)
        i += 1

    return violations


def check_css(text: str, base_line: int = 1) -> list[Violation]:
    """Return violations for `/* ... */` comments in CSS.

    Args:
        text: CSS source text.
        base_line: Starting 1-based line number in the host file.

    Returns:
        List of `(line, kind, snippet)` tuples.
    """
    violations: list[Violation] = []
    length = len(text)
    i = 0
    line = base_line
    while i < length:
        ch = text[i]
        if ch in ("'", '"'):
            quote_char = ch
            i += 1
            while i < length:
                if text[i] == "\\" and i + 1 < length:
                    line += text[i : i + 2].count("\n")
                    i += 2
                elif text[i] == quote_char:
                    i += 1
                    break
                else:
                    if text[i] == "\n":
                        line += 1
                    i += 1
            continue
        if ch == "/" and i + 1 < length and text[i + 1] == "*":
            end = text.find("*/", i + 2)
            end_idx = length if end == -1 else end + 2
            block = text[i:end_idx]
            violations.append((line, "css-comment", _snippet(block)))
            line += block.count("\n")
            i = end_idx
            continue
        if ch == "\n":
            line += 1
        i += 1
    return violations


def check_html_comments(text: str, base_line: int = 1) -> list[Violation]:
    """Return violations for `<!-- ... -->` comments in HTML/Vue templates.

    Args:
        text: Markup text outside `<script>` and `<style>`.
        base_line: Starting 1-based line number in the host file.

    Returns:
        List of `(line, kind, snippet)` tuples.
    """
    violations: list[Violation] = []
    for match in re.finditer(r"<!--[\s\S]*?-->", text):
        lineno = base_line + text.count("\n", 0, match.start())
        violations.append((lineno, "html-comment", _snippet(match.group(0))))
    return violations


def _offset_violations(violations: list[Violation], offset: int) -> list[Violation]:
    return [(ln + offset, kind, snip) for ln, kind, snip in violations]


def check_vue(text: str) -> list[Violation]:
    """Return comment violations across template, script, and style blocks in Vue SFCs.

    Args:
        text: Full Vue single-file component text.

    Returns:
        Sorted list of `(line, kind, snippet)` tuples.
    """
    violations: list[Violation] = []
    pattern = re.compile(r"(<(script|style)\b[^>]*>)([\s\S]*?)(</\2>)", re.IGNORECASE)
    pos = 0
    for match in pattern.finditer(text):
        outside = text[pos : match.start()]
        outside_base = text.count("\n", 0, pos) + 1
        violations.extend(check_html_comments(outside, base_line=outside_base))

        tag_name = match.group(2).lower()
        body = match.group(3)
        body_start_line = text.count("\n", 0, match.start(3)) + 1
        if tag_name == "script":
            violations.extend(_offset_violations(check_js_ts(body, is_dts=False), body_start_line - 1))
        else:
            violations.extend(check_css(body, base_line=body_start_line))
        pos = match.end()

    tail = text[pos:]
    tail_base = text.count("\n", 0, pos) + 1
    violations.extend(check_html_comments(tail, base_line=tail_base))
    violations.sort(key=lambda item: item[0])
    return violations


def check_yaml(text: str) -> list[Violation]:
    """Return violations for YAML `#` comments and `#` comments inside block scalars.

    Args:
        text: YAML file content.

    Returns:
        List of `(line, kind, snippet)` tuples.
    """
    violations: list[Violation] = []
    block_indent: int | None = None

    for lineno, raw_line in enumerate(text.splitlines(), start=1):
        stripped = raw_line.lstrip(" ")
        indent = len(raw_line) - len(stripped)

        if block_indent is not None:
            if stripped == "" or indent > block_indent:
                if stripped.startswith("#"):
                    violations.append((lineno, "yaml-block-comment", _snippet(stripped)))
                continue
            block_indent = None

        if stripped.startswith("#"):
            violations.append((lineno, "yaml-comment", _snippet(stripped)))
            continue

        quote: str | None = None
        escaped = False
        comment_idx: int | None = None
        for idx, ch in enumerate(raw_line):
            if escaped:
                escaped = False
                continue
            if quote == '"' and ch == "\\":
                escaped = True
                continue
            if quote is not None:
                if ch == quote:
                    quote = None
                continue
            if ch in ("'", '"'):
                quote = ch
            elif ch == "#" and (idx == 0 or raw_line[idx - 1].isspace()):
                comment_idx = idx
                break

        code_part = raw_line if comment_idx is None else raw_line[:comment_idx]
        if comment_idx is not None:
            violations.append((lineno, "yaml-comment", _snippet(raw_line[comment_idx:])))

        if re.search(r":\s+[|>][+-]?\d*\s*$", code_part):
            block_indent = indent
        elif re.match(r"^\s*-\s+[|>][+-]?\d*\s*$", code_part):
            block_indent = indent

    return violations


def check_toml(text: str) -> list[Violation]:
    """Return violations for `#` comments outside TOML string literals.

    Args:
        text: TOML file content.

    Returns:
        List of `(line, kind, snippet)` tuples.
    """
    violations: list[Violation] = []
    length = len(text)
    i = 0
    line = 1
    while i < length:
        ch = text[i]
        if ch in ("'", '"'):
            if text[i : i + 3] == ch * 3:
                delim = ch * 3
                i += 3
                while i < length:
                    if ch == '"' and text[i] == "\\" and i + 1 < length:
                        line += text[i : i + 2].count("\n")
                        i += 2
                    elif text[i : i + 3] == delim:
                        i += 3
                        break
                    else:
                        if text[i] == "\n":
                            line += 1
                        i += 1
            else:
                quote_char = ch
                i += 1
                while i < length:
                    if quote_char == '"' and text[i] == "\\" and i + 1 < length:
                        i += 2
                    elif text[i] == quote_char:
                        i += 1
                        break
                    elif text[i] == "\n":
                        line += 1
                        i += 1
                        break
                    else:
                        i += 1
            continue

        if ch == "#":
            end = text.find("\n", i)
            end_idx = length if end == -1 else end
            violations.append((line, "toml-comment", _snippet(text[i:end_idx])))
            i = end_idx
            continue

        if ch == "\n":
            line += 1
        i += 1

    return violations


def check_shell_script(text: str) -> list[Violation]:
    """Return violations for `#` comments in shell scripts (allowing line-1 shebang).

    Args:
        text: Shell script content.

    Returns:
        List of `(line, kind, snippet)` tuples.
    """
    violations: list[Violation] = []
    for lineno, raw_line in enumerate(text.splitlines(), start=1):
        stripped = raw_line.lstrip()
        if lineno == 1 and stripped.startswith("#!"):
            continue
        if stripped.startswith("#"):
            violations.append((lineno, "shell-comment", _snippet(stripped)))
    return violations


def check_line_hash(text: str, allow_inline: bool) -> list[Violation]:
    """Return violations for `#` comments in line-oriented config files.

    Args:
        text: File content (`requirements.txt` or `.gitignore`).
        allow_inline: Whether to flag whitespace-preceded inline `#` comments.

    Returns:
        List of `(line, kind, snippet)` tuples.
    """
    violations: list[Violation] = []
    for lineno, raw_line in enumerate(text.splitlines(), start=1):
        stripped = raw_line.lstrip()
        if stripped.startswith("#"):
            violations.append((lineno, "hash-comment", _snippet(stripped)))
            continue
        if allow_inline:
            for idx, ch in enumerate(raw_line):
                if ch == "#" and idx > 0 and raw_line[idx - 1].isspace():
                    violations.append((lineno, "hash-comment", _snippet(raw_line[idx:])))
                    break
    return violations


def check_file(path: str, rel_path: str) -> list[Violation]:
    """Dispatch comment checks according to file extension or basename.

    Args:
        path: Absolute path to the file.
        rel_path: Repository-relative path to the file.

    Returns:
        List of `(line, kind, snippet)` tuples.
    """
    name = os.path.basename(rel_path)
    ext = os.path.splitext(name)[1].lower()

    if ext == ".py":
        with open(path, "rb") as file_obj:
            return check_python(file_obj.read())
    if ext in {".ts", ".js", ".mjs"}:
        with open(path, encoding="utf-8") as file_obj:
            return check_js_ts(file_obj.read(), is_dts=name.endswith(".d.ts"))
    if ext == ".vue":
        with open(path, encoding="utf-8") as file_obj:
            return check_vue(file_obj.read())
    if ext == ".css":
        with open(path, encoding="utf-8") as file_obj:
            return check_css(file_obj.read())
    if ext == ".html":
        with open(path, encoding="utf-8") as file_obj:
            return check_html_comments(file_obj.read())
    if ext in {".yaml", ".yml"}:
        with open(path, encoding="utf-8") as file_obj:
            return check_yaml(file_obj.read())
    if ext == ".toml":
        with open(path, encoding="utf-8") as file_obj:
            return check_toml(file_obj.read())
    if ext == ".sh":
        with open(path, encoding="utf-8") as file_obj:
            return check_shell_script(file_obj.read())
    if name == "requirements.txt":
        with open(path, encoding="utf-8") as file_obj:
            return check_line_hash(file_obj.read(), allow_inline=True)
    if name == ".gitignore":
        with open(path, encoding="utf-8") as file_obj:
            return check_line_hash(file_obj.read(), allow_inline=False)
    return []


def is_checked_file(filename: str) -> bool:
    """Return True if the file type is subject to the no-comments check.

    Args:
        filename: Base filename.

    Returns:
        True when the file extension or basename is covered.
    """
    ext = os.path.splitext(filename)[1].lower()
    if ext in {".py", ".ts", ".js", ".mjs", ".vue", ".css", ".html", ".yaml", ".yml", ".toml", ".sh"}:
        return True
    return filename in {"requirements.txt", ".gitignore"}


def main(root: str | None = None) -> int:
    """Scan repository files and report any forbidden ordinary comments.

    Args:
        root: Optional repository root directory. Defaults to parent of `tools/`.

    Returns:
        Exit code `0` when clean, `1` when any violation is found.
    """
    repo_root = root or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    checked = 0
    total_violations = 0

    for dirpath, dirnames, filenames in os.walk(repo_root):
        dirnames[:] = sorted(dirname for dirname in dirnames if dirname not in SKIP_DIRS)
        for filename in sorted(filenames):
            if not is_checked_file(filename):
                continue
            full_path = os.path.join(dirpath, filename)
            rel_path = os.path.relpath(full_path, repo_root).replace(os.sep, "/")
            checked += 1
            for lineno, kind, snippet in check_file(full_path, rel_path):
                print(f"{rel_path}:{lineno}: {kind}: {snippet}")
                total_violations += 1

    if total_violations:
        print(f"Failed: found {total_violations} forbidden comment(s) across {checked} file(s).")
        return 1

    print(f"Checked {checked} files: 0 forbidden comments found.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

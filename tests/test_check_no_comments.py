"""禁止普通注释检查工具单元测试."""

from __future__ import annotations

import unittest

from tools import check_no_comments as cnc


class TestCheckNoComments(unittest.TestCase):
    """tools/check_no_comments.py 各语言词法检查单元测试."""

    def test_python_checker(self) -> None:
        """检出 # 注释并放行 docstring 与字符串内 #."""
        self.assertTrue(cnc.check_python(b"x = 1  # bad\n"))
        self.assertFalse(cnc.check_python(b'"""doc"""\nx = "# ok"\n'))

    def test_python_bare_string_checker(self) -> None:
        """检出非 docstring 独立字符串表达式并放行合法 docstring 与字符串值."""
        clean_python_source = (
            b'"""module doc."""\n\n'
            b"class SampleClass:\n"
            b'    """class doc."""\n\n'
            b"    def sync_method(self) -> str:\n"
            b'        """method doc."""\n'
            b'        label = "assigned string"\n'
            b"        print(label)\n"
            b'        return "ok"\n\n'
            b"    async def async_method(self) -> str:\n"
            b'        """async doc."""\n'
            b'        return "async ok"\n'
        )
        self.assertEqual(cnc.check_python(clean_python_source), [])

        function_bare_note = b'def sample() -> int:\n    """func doc."""\n    "step 1"\n    return 1\n'
        function_violations = cnc.check_python(function_bare_note)
        self.assertEqual(len(function_violations), 1)
        self.assertEqual(function_violations[0][0], 3)
        self.assertEqual(function_violations[0][1], "python-bare-string")

        branch_bare_note = b'if True:\n    "branch note"\n'
        branch_violations = cnc.check_python(branch_bare_note)
        self.assertEqual(len(branch_violations), 1)
        self.assertEqual(branch_violations[0][1], "python-bare-string")

        extra_top_note = b'"""module doc."""\n"extra note"\nclass Box:\n    """class doc."""\n    "class note"\n'
        extra_violations = cnc.check_python(extra_top_note)
        self.assertEqual([item[1] for item in extra_violations], ["python-bare-string", "python-bare-string"])
        self.assertEqual([item[0] for item in extra_violations], [2, 5])

        invalid_with_comment = b"def broken(:\n    pass  # trailing\n"
        self.assertEqual([item[1] for item in cnc.check_python(invalid_with_comment)], ["python-comment"])
        invalid_no_comment = b"def broken(:\n    pass\n"
        self.assertEqual(cnc.check_python(invalid_no_comment), [])

    def test_js_ts_and_vue_checker(self) -> None:
        """检出 // 与非 JSDoc /* */, 放行 JSDoc、正则、URL、模板串与 .d.ts 指令."""
        self.assertTrue(cnc.check_js_ts("const a = 1 // bad\n"))
        self.assertTrue(cnc.check_js_ts("/* bad */ const a = 1\n"))
        self.assertTrue(cnc.check_js_ts("/**/\n"))
        clean_ts = (
            "/** valid jsdoc */\n"
            "const url = 'http://localhost:5002'\n"
            "const tpl = `${proto}//${host}/ws`\n"
            "const re = /[&<>\"']/g\n"
        )
        self.assertFalse(cnc.check_js_ts(clean_ts))
        self.assertFalse(cnc.check_js_ts('/// <reference types="vite/client" />\n', is_dts=True))
        self.assertTrue(cnc.check_js_ts('/// <reference types="vite/client" />\n', is_dts=False))

        bad_vue = "<template><!-- bad --><div/></template><script>const x = 1 // bad\n</script><style>/* bad */</style>"
        self.assertEqual(len(cnc.check_vue(bad_vue)), 3)

    def test_yaml_toml_shell_and_line_hash(self) -> None:
        """YAML（含 block scalar）、TOML、Shell 与行式配置文件检查."""
        self.assertTrue(cnc.check_yaml("a: 1 # bad\n"))
        self.assertTrue(cnc.check_yaml("run: |\n  # shell bad\n  echo ok\n"))
        self.assertFalse(cnc.check_yaml('url: "http://example.com#frag"\n'))
        self.assertTrue(cnc.check_toml('a = "1" # bad\n'))
        self.assertFalse(cnc.check_toml('a = "1 # ok"\n'))
        self.assertFalse(cnc.check_shell_script("#!/usr/bin/env bash\nset -e\n"))
        self.assertTrue(cnc.check_shell_script("#!/usr/bin/env bash\n# bad\nset -e\n"))
        self.assertTrue(cnc.check_line_hash("torch==2.6.0 # bad\n", allow_inline=True))
        self.assertTrue(cnc.check_line_hash("# bad\n*.pyc\n", allow_inline=False))


if __name__ == "__main__":
    unittest.main()

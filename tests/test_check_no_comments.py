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

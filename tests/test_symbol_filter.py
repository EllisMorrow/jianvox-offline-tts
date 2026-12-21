import tempfile
from pathlib import Path
from types import SimpleNamespace
import unittest

from symbol_filter import (
    filter_symbols,
    parse_ignored_symbols,
    BUILTIN_COMMON_SYMBOLS,
    BUILTIN_COMMON_SYMBOLS_LIST,
    DEFAULT_IGNORED_SYMBOLS,
    LEGACY_DEFAULT_IGNORED_SYMBOLS,
    SYMBOL_SEPARATOR,
)
from settings import Preferences
from reader_app import App
from reader_core import split_text
from version import VERSION


class SymbolFilterTests(unittest.TestCase):
    def test_markdown_defaults_and_preserved_user_customization(self):
        self.assertEqual(Preferences().ignored_symbols, DEFAULT_IGNORED_SYMBOLS)
        self.assertTrue(Preferences().markdown_filter_enabled)
        self.assertTrue(Preferences().builtin_symbols_enabled)
        self.assertTrue(Preferences().symbol_filter_enabled)
        self.assertEqual(VERSION, "1.2.0")
        self.assertEqual(filter_symbols('# **重点** ==高亮== ~~删除~~ `代码` > 引用 | 表格',
                                        False, '', markdown_enabled=True),
                         '重点 高亮 删除 代码 引用 表格')
        self.assertEqual(filter_symbols('→ 下一步 • 重点 ★ 推荐 ✓ 完成 ※ 说明 ───',
                                        False, '', markdown_enabled=False, builtin_enabled=True),
                         '下一步 重点 推荐 完成 说明')
        self.assertEqual(filter_symbols('-12.5 + 3，结束。', True, DEFAULT_IGNORED_SYMBOLS,
                                        markdown_enabled=True, builtin_enabled=True),
                         '-12.5 + 3，结束。')
        self.assertEqual(filter_symbols('价格 $9.9，时间 10:30，1. 第一步。', True, DEFAULT_IGNORED_SYMBOLS,
                                        markdown_enabled=True, builtin_enabled=True),
                         '价格 $9.9，时间 10:30，1. 第一步。')
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/'prefs.json'
            Preferences(ignored_symbols='').save(path)
            self.assertEqual(Preferences.load(path).ignored_symbols, '')

    def test_builtin_symbols_are_independent_of_custom_filter(self):
        self.assertGreaterEqual(len(BUILTIN_COMMON_SYMBOLS_LIST), 30)
        for sym in ('→', '←', '•', '◆', '★', '✓', '✗', '☐', '☑', '※', '─', '│'):
            self.assertIn(sym, BUILTIN_COMMON_SYMBOLS_LIST)
        self.assertIn(SYMBOL_SEPARATOR, BUILTIN_COMMON_SYMBOLS)
        self.assertEqual(filter_symbols('→ 保留此箭头', False, '', builtin_enabled=False), '→ 保留此箭头')
        self.assertEqual(filter_symbols('→ 隐藏此箭头', False, '', builtin_enabled=True), '隐藏此箭头')

    def test_loading_status_format_progress_and_eta(self):
        start = App.format_loading_status(0.0, 30.0)
        self.assertIn("0%", start)
        self.assertIn("预计剩余约 30 秒", start)
        mid = App.format_loading_status(15.0, 30.0)
        self.assertIn("50%", mid)
        self.assertIn("预计剩余约 15 秒", mid)
        slow = App.format_loading_status(45.0, 30.0)
        self.assertNotIn("100%", slow)
        self.assertIn("即将完成", slow)

    def test_markdown_structures_normalized_to_prevent_tts_hallucinations(self):
        md = (
            "### 标题\n"
            "---\n"
            "查看 [官方文档](https://example.com/docs?a=1#top) 和 ![示意图](https://example.com/a.png)。\n"
            "参考 [这里][ref1] 和 [[笔记名|显示名]] 以及 ![[附件.png]]。\n"
            "[ref1]: https://example.com \"title\"\n"
            "自动链接 <https://example.com> 和 <user@example.com>。\n"
            "<!-- 隐藏注释 --><span>行内HTML</span>\n"
            "```python\n"
            "print('hi')\n"
            "```\n"
            "| 名称 | 价格 |\n"
            "| --- | :---: |\n"
            "| 苹果 | $5 |\n"
            "> [!NOTE] 提示标题\n"
            "> 引用正文[^1]\n"
            "[^1]: 脚注说明\n"
            "- [ ] 待办事项\n"
            "- [x] 已完成事项\n"
            "- 列表条目\n"
            "$$x + y$$\n"
            "转义 \\*星号\\* 结束。"
        )
        # Markdown cleanup must work independently even when custom symbol filtering is OFF.
        out = filter_symbols(md, False, '', markdown_enabled=True)
        for noise in (
            "###", "---", "https://", "example.com", "user@example.com",
            "ref1", "隐藏注释", "<span>", "</span>", "```", "python",
            ":---:", "|", "[!NOTE]", "[^1]", "- [ ]", "- [x]", "$$", "\\", "附件.png",
        ):
            self.assertNotIn(noise, out, f"Unexpected markdown noise {noise!r} in:\n{out}")
        for kept in (
            "标题", "官方文档", "示意图", "这里", "显示名", "print('hi')",
            "名称 价格", "苹果 $5", "提示标题", "引用正文", "脚注说明",
            "待办事项", "已完成事项", "列表条目", "x + y", "星号",
        ):
            self.assertIn(kept, out, f"Missing readable text {kept!r} in:\n{out}")

    def test_delimited_custom_patterns_match_literally(self):
        custom = DEFAULT_IGNORED_SYMBOLS + SYMBOL_SEPARATOR + "注：\n[TODO]" + SYMBOL_SEPARATOR + "AI 生成"
        text = "注：请注意这里有 [TODO] 和 TODO，由 AI 生成。"
        self.assertEqual(
            filter_symbols(text, True, custom, markdown_enabled=False),
            "请注意这里有 和 TODO，由 。",
        )

    def test_legacy_default_migrates_while_custom_value_is_preserved(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'settings.json'
            path.write_text(f'{{"ignored_symbols": "{LEGACY_DEFAULT_IGNORED_SYMBOLS}"}}', encoding='utf-8')
            self.assertEqual(Preferences.load(path).ignored_symbols, DEFAULT_IGNORED_SYMBOLS)

            path.write_text('{"ignored_symbols": "*#"}', encoding='utf-8')
            self.assertEqual(Preferences.load(path).ignored_symbols, '*#')

    def test_literal_characters_no_regex_and_whitespace_preserved(self):
        text = '**你好** # Hello_world~ [test].\n下一行。'
        result = filter_symbols(text, True, '*#_~[] .\n')
        self.assertEqual(result, '你好  Helloworld test\n下一行。')
        self.assertEqual(text, '**你好** # Hello_world~ [test].\n下一行。')
        self.assertEqual(filter_symbols(text, False, text), text)
        self.assertEqual(filter_symbols(text, True, ''), text)

    def test_same_app_preparation_and_no_symbols_leaves_no_readable_text(self):
        app = App.__new__(App)
        app.preferences = SimpleNamespace(symbol_filter_enabled=True, ignored_symbols='*#')
        self.assertEqual(app.prepare_speech_text('*中文# English'), '中文 English')
        with self.assertRaises(ValueError):
            split_text(app.prepare_speech_text('**##'))
        app.preferences.symbol_filter_enabled = False
        self.assertEqual(app.prepare_speech_text('**##'), '**##')

    def test_preferences_persist_and_old_settings_default_on(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'settings.json'
            path.write_text('{}')
            loaded_empty = Preferences.load(path)
            self.assertTrue(loaded_empty.markdown_filter_enabled)
            self.assertTrue(loaded_empty.symbol_filter_enabled)
            prefs = Preferences(markdown_filter_enabled=False, symbol_filter_enabled=True, ignored_symbols='*#_')
            prefs.save(path)
            loaded = Preferences.load(path)
            self.assertFalse(loaded.markdown_filter_enabled)
            self.assertTrue(loaded.symbol_filter_enabled)
            self.assertEqual(loaded.ignored_symbols, '*#_')
            loaded.symbol_filter_enabled = False
            loaded.save(path)
            self.assertEqual(Preferences.load(path).ignored_symbols, '*#_')

    def test_invalid_preferences_are_rejected(self):
        for prefs in (Preferences(markdown_filter_enabled='yes'),
                      Preferences(symbol_filter_enabled='yes'),
                      Preferences(ignored_symbols='*'*501)):
            with self.assertRaises(ValueError):
                prefs.validate()

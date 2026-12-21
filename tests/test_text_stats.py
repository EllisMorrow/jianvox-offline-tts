import unittest

from text_stats import count_text_stats, format_text_stats_tooltip


class TextStatsTests(unittest.TestCase):
    def test_empty_text(self):
        stats = count_text_stats("")
        self.assertEqual(stats.total_words, 0)
        self.assertEqual(stats.cjk_chars, 0)
        self.assertEqual(stats.en_words, 0)
        self.assertEqual(stats.numbers, 0)
        self.assertEqual(stats.punctuation, 0)
        self.assertEqual(stats.non_space_chars, 0)
        self.assertEqual(stats.raw_chars, 0)
        self.assertEqual(stats.paragraphs, 0)

    def test_chinese_punctuation_not_counted_as_words(self):
        stats = count_text_stats("你好，世界！")
        self.assertEqual(stats.cjk_chars, 4)
        self.assertEqual(stats.en_words, 0)
        self.assertEqual(stats.punctuation, 2)
        self.assertEqual(stats.total_words, 4)
        self.assertEqual(stats.non_space_chars, 6)
        self.assertEqual(stats.paragraphs, 1)

    def test_english_words_and_contractions(self):
        stats = count_text_stats("Hello world, I don't stop.")
        self.assertEqual(stats.cjk_chars, 0)
        self.assertEqual(stats.en_words, 5)
        self.assertEqual(stats.total_words, 5)
        self.assertEqual(stats.punctuation, 2)  # comma and period

    def test_mixed_cjk_english_numbers_and_multiline(self):
        text = "我有 3 个 Apple。\n\n第 12.5 次测试，done!"
        stats = count_text_stats(text)
        self.assertEqual(stats.cjk_chars, 7)  # 我有(2) 个(1) 第(1) 次测试(3)
        self.assertEqual(stats.en_words, 2)   # Apple, done
        self.assertEqual(stats.numbers, 2)    # 3, 12.5
        self.assertEqual(stats.total_words, 11)
        self.assertEqual(stats.paragraphs, 2)

        tip = format_text_stats_tooltip(stats)
        self.assertIn("中文字数：7 字", tip)
        self.assertIn("英文单词：2 词", tip)
        self.assertIn("数字组数：2 组", tip)
        self.assertIn("非空行数 / 段落：2 行", tip)


if __name__ == "__main__":
    unittest.main()

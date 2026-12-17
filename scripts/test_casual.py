import unittest

from humanizer_audit import audit


def signals(text, genre):
    return [item["signal"] for item in audit(text, genre)["findings"]]


class CasualWritingTests(unittest.TestCase):
    def test_chat_fragments(self):
        for text in ("Will send in a few minutes", "You're using the old build?",
                     "That job we queued yesterday, is it still running @Jo ?"):
            self.assertEqual(signals(text, "chat"), [])

    def test_chat_only(self):
        text = "Just a quick update.\nPlease let me know if you have any questions."
        self.assertEqual(signals(text, "chat"), ["chat_preamble", "chat_stock_signoff"])
        self.assertEqual(signals(text, "general"), [])

    def test_post_only(self):
        text = "I’m thrilled to announce it. Drop your thoughts below!"
        self.assertEqual(signals(text, "casual-post"),
                         ["post_launch_copy", "post_engagement_prompt"])
        self.assertEqual(signals(text, "chat"), [])

    def test_ignore_quoted_prompts(self):
        text = "> I am excited to announce it.\n~~~\nDrop a comment below.\n~~~\n`Drop a comment below`"
        self.assertEqual(signals(text, "casual-post"), [])

    def test_existing_genres(self):
        self.assertIn("inquiry_missing_direct_question", signals("Will send", "inquiry-email"))
        self.assertIn("invisible_or_directional_unicode", signals("A\u200bB", "chat"))


if __name__ == "__main__":
    unittest.main()

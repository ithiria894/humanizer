import unittest

from humanizer_audit import audit, compare_drafts


def review(source, draft):
    return [f["signal"] for f in compare_drafts(source, draft, "chat")]


class RedditTests(unittest.TestCase):
    def test_terse_reply_can_stand(self):
        for line in ["used the CLI", "didn't think of that", "the agent did", "really really slow"]:
            self.assertEqual(review(line, line), [])

    def test_added_backstory(self):
        self.assertIn("check_personal_claim", review("try a hook", "I tried that too, try a hook"))

    def test_lost_personal_detail(self):
        self.assertIn("check_personal_claim", review("my laptop froze", "laptops freeze"))

    def test_padding(self):
        self.assertIn("short_reply_expanded", review("used the CLI",
            "The tool used to achieve the result described in the original post was the command line interface on Linux."))

    def test_qualifications(self):
        for old, new in [("I think it runs", "It runs"), ("it didn't freeze", "it froze"),
                         ("only the browser closes", "the browser closes")]:
            self.assertIn("check_claim_wording", review(old, new))
        self.assertEqual(review("the agent", "an agent"), [])

    def test_per_sentence(self):
        changes = compare_drafts("6 GB might fit. 8 GB won't.",
                                 "6 GB fits. 8 GB won't.", "casual-post")
        self.assertEqual([x["anchor"] for x in changes], ["6GB"])

    def test_protected_and_bilingual(self):
        self.assertEqual(review("> I tried it\nno timeout", "no timeout"), [])
        self.assertEqual(review("我用 CLI", "I used the CLI"), [])
        self.assertEqual(compare_drafts("I might", "I will", "general"), [])

    def test_recap_vs_measurement(self):
        for text in ("Total RAM changed. Overall memory usage dropped.",
                     "Is it faster overall?", "Works.\n> Overall, a win.",
                     "I hope this helps with the test.", "Works.\n`Overall, fine.`"):
            self.assertNotIn("check_recap", [x["signal"] for x in audit(text, "chat")["findings"]])
        for line in ("Works. Overall, it works.", "It runs.\nI hope this helps!"):
            self.assertIn("check_recap", [x["signal"] for x in audit(line, "chat")["findings"]])


if __name__ == "__main__":
    unittest.main()

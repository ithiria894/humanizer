import hashlib
import unittest

from humanizer_audit import audit, compare_drafts


class RevisionTests(unittest.TestCase):
    def test_protected_text_does_not_leak_into_style(self):
        raw = ("> I hope this message finds you well.\n`leverage`\n"
               "~~~py\nprint('transformative journey')\n~~~\n"
               "[repo](https://example.org/engage)\nLet that sink in.")
        result = audit(raw, "casual-post")
        self.assertEqual(result["sha256"], hashlib.sha256(raw.encode()).hexdigest())
        self.assertEqual([(f["signal"], f["line"]) for f in result["findings"]],
                         [("staged_aside", 7)])
        self.assertEqual(audit("Just a test\n`a\u200bb`", "chat")["findings"][0]["signal"],
                         "invisible_or_directional_unicode")

    def test_link_label_still_reviewed(self):
        self.assertIn("inflated_verb", [f["signal"] for f in
                      audit("[leverage](https://example.org)", "chat")["findings"]])

    def test_reply_starts_where_requested(self):
        line = "didn't prompt it very well, was trying to show the problem"
        for text, expected in [(line, []), ("haha my bad, " + line,
                               ["added_reaction", "opening_changed"])]:
            result = audit(text, "chat", source=line, opening="didn't prompt it very well")
            self.assertEqual([f["signal"] for f in result["findings"]], expected)

    def test_authors_laughter_and_real_question(self):
        line = "lol did it crash again?"
        self.assertFalse(audit(line, "chat", source=line)["findings"])
        self.assertFalse(audit("What happens if Claude dies?", "casual-post")["findings"])

    def test_measurement_change(self):
        diff = compare_drafts("Runs used 6 GB and 6 GB.", "Runs used 6GB and 6 GiB.", "chat")
        self.assertEqual([(f["signal"], f["value"]) for f in diff],
                         [("detail_removed", "6GB"), ("detail_added", "6GiB")])

    def test_source_compare(self):
        source = '2026-11-03 “yes” `run 3` [repo](https://example.org/v2)'
        after = '2026-03-11 "no" `run 4` https://example.org/v3'
        hits = compare_drafts(source, after, "general")
        self.assertCountEqual([f["kind"] for f in hits], ["code", "date", "quote", "url"]*2)
        self.assertFalse(compare_drafts('「yes」 3 GB https://example.org/v2.',
                         '"yes" 3GB [here](https://example.org/v2)', 'chat'))

    def test_keep_is_literal_and_case_sensitive(self):
        hits = audit("see ramroom", "chat", keep=["Ramroom", "see", "Ramroom"])["findings"]
        self.assertEqual(hits, [{"signal": "missing_exact_text", "phrase": "Ramroom"}])

    def test_fenced_code_is_still_compared(self):
        change = compare_drafts("~~~\nrun 3\n~~~", "~~~\nrun 5\n~~~", "chat")
        self.assertEqual([x["kind"] for x in change], ["code", "code"])

    def test_count_is_same_but_label_changed(self):
        changes = compare_drafts("5 freezes", "5 reboots", "chat")
        self.assertEqual([x["signal"] for x in changes], ["count_label_changed"])
        self.assertFalse(compare_drafts("1 test, 1 build", "1 build, 1 test", "chat"))
        self.assertFalse(compare_drafts("5 次", "5 incidents", "chat"))

    def test_modal_change_is_now_reviewed(self):
        hit = compare_drafts("5 jobs can run", "5 jobs always run", "chat")[0]
        self.assertEqual(hit["anchor"], "5")
        self.assertEqual(set(hit["check"]), {"possibility", "scope"})

    def test_no_semantic_guarantee(self):
        self.assertFalse(compare_drafts("The app froze", "The laptop froze", "chat"))

    def test_check_unsourced_reaction(self):
        result = audit("haha my bad, got it", "chat")
        self.assertEqual(result["findings"][0]["signal"], "check_opening_reaction")


if __name__ == "__main__":
    unittest.main()

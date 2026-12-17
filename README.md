# Humanizer

You wrote “I think 5 jobs can run.” The rewrite says “5 jobs always run.”
The number survived. The promise changed.

Humanizer pairs an editing skill for Claude Code and Codex with a local Python
checker. The skill rewrites text for the reader. The checker shows what
changed so you can decide which edits to keep.

## Try the checker

Use Python 3.10 or newer. The checker uses only the standard library.

```sh
git clone https://github.com/ithiria894/humanizer.git
cd humanizer
mkdir -p drafts
printf 'I think 5 jobs can run.\n' > drafts/before.txt
printf '5 jobs always run.\n' | python3 scripts/humanizer_audit.py --genre chat --source drafts/before.txt
```

Look for `check_claim_wording` and `check_personal_claim`. The first flags
changes to words like “can” and “always”. The second asks whether the
writer's perspective disappeared. Use `--keep` for exact phrases,
`--opening` for required first words and `--json` for structured output.

The checker reads local files or standard input. Reports can contain excerpts.
Keep drafts and reports private. Heuristics can miss meaning changes or flag
perfectly good sentences. They cannot identify who wrote a text.

## Use the editing skill

Give your assistant [SKILL.md](SKILL.md) and a draft, or clone this repository
into an unused skill directory. Pick the command for your assistant. If you
already have a skill named humanizer, keep it and use the file directly.

```sh
# Claude Code
git clone https://github.com/ithiria894/humanizer.git ~/.claude/skills/humanizer
# Codex
git clone https://github.com/ithiria894/humanizer.git ~/.agents/skills/humanizer
```

Try asking “Humanizer, turn this into a short Reddit reply. Keep my opening
and the full link. Tell me if the rewrite changes what I claimed.”

## Tests

```sh
python3 -m unittest discover -s scripts
```

## Credits

This project grew out of a customized copy of [blader/humanizer](https://github.com/blader/humanizer).
The standalone instructions and local revision checker focus on preserving
the writer's intent. See the [MIT license](LICENSE).

# skillcheck

**A linter for Agent Skills.** It catches the mistakes that make a skill silently fail to load or never trigger, before you publish it.

Agent skills (a folder with a `SKILL.md`) now work in Claude Code, Codex and other agents, and new skill packs show up on GitHub every week. Most of them are never validated. `skillcheck` finds:

- **Frontmatter problems**: it is missing or unclosed, keys are duplicated, the `name` or `description` is missing
- **Bad names**: not `lowercase-with-hyphens`, over 64 chars, a reserved word, different from the folder name, or the same name used by two skills
- **Weak descriptions**: over 1024 chars, too short, contains XML tags, written as "I/You", or doesn't say *when* to use the skill
- **Broken references**: `[links](scripts/x.py)` and bare `references/foo.md` paths that point to files that don't exist
- **Leaked secrets**: AWS, GitHub, Anthropic, OpenAI and Slack tokens, private keys, bundled `.env` files
- **Bloat**: a `SKILL.md` body over 500 lines, files over 5 MB, shell scripts without a shebang

Zero dependencies, Python 3.10+.

## Install

```bash
pipx install git+https://github.com/QyrkOguz/skillcheck
# or run without installing
git clone https://github.com/QyrkOguz/skillcheck && python3 -m skillcheck ~/.claude/skills
```

## Usage

```bash
skillcheck                      # search the current directory for SKILL.md files
skillcheck .claude/skills       # a folder of skills
skillcheck my-skill/SKILL.md    # one skill
skillcheck --strict             # fail on warnings too
skillcheck --ignore unknown-key --ignore name-reserved
skillcheck --format json        # machine-readable output
```

```
skills/BadSkill/SKILL.md: error [name-format] 'name' 'Bad_Skill' must be lowercase letters, digits and single hyphens
skills/BadSkill/SKILL.md: warning [description-trigger] 'description' does not say when to use the skill (e.g. 'Use when ...')
skills/BadSkill/SKILL.md:7: error [broken-reference] referenced file does not exist: references/missing.md
skills/BadSkill/notes.txt:1: error [secret] possible github-token in file

1 skill(s) checked: 3 error(s), 1 warning(s)
```

Exit codes: `0` = OK, `1` = errors found (or warnings with `--strict`), `2` = no skills found.

## GitHub Action

```yaml
- uses: actions/checkout@v4
- uses: QyrkOguz/skillcheck@main
  with:
    paths: skills
    args: --strict
```

Inside GitHub Actions, findings appear as inline annotations on the pull request.

## Rules

| Rule | Severity |
|---|---|
| `frontmatter`, `encoding` | error |
| `name-missing`, `name-type`, `name-length`, `name-format`, `name-duplicate` | error |
| `name-reserved`, `name-dir-mismatch` | warning |
| `description-missing`, `description-type`, `description-length`, `description-xml` | error |
| `description-short`, `description-trigger`, `description-person` | warning |
| `unknown-key`, `bom` | warning |
| `body-empty`, `broken-reference`, `secret`, `secret-file`, `allowed-tools-type` | error |
| `body-long`, `large-file`, `windows-path`, `script-shebang` | warning |

## License

MIT

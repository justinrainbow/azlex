# ADR 0009: The agent skill is versioned with the server under `skills/`

- Status: accepted
- Date: 2026-10-17

## Context

An agent needs more than tools: it needs to know when to use them, how to
cite Arizona statutes and session laws, and how to relay the caveats the
server returns. That guidance is a skill. `.claude/` is ignored by git in
this repository, so a skill placed there would not be versioned, and a
plugin bundling skill and server is more packaging than the first release
needs.

## Decision

The skill lives in `skills/azlex-statutes/` (a `SKILL.md` plus reference
files) in this repository, versioned alongside the server whose tools it
describes. Users copy or symlink it into their agent's skills directory. A
plugin that bundles the skill with the server configuration may follow once
the server is hosted.

## Consequences

- Skill and server change together; a tool contract change updates the skill
  in the same commit.
- The caveat codes are documented once, in the skill's reference file, and
  used verbatim by the server.

## Update (2026-11-22)

`.claude/` is no longer wholly ignored: `.gitignore` keeps `.claude/agents/`, `.claude/skills/` and
`.claude/settings.json` under version control (ADR 0011), though other files there stay local. The consumer skill
stays in `skills/azlex-statutes/`. The plugin that was left for later exists: `.claude-plugin/plugin.json` bundles
the skill with the server (started with `uvx`), and `.claude-plugin/marketplace.json` lists it, so hosting the server
is not a condition of it.

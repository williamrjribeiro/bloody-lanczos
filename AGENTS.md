This is a Blood package (`package.blood` + `.blood` files).

## Before writing any Blood
Read the Blood skill first, in full: /home/box/.blood/default/share/skill/SKILL.md
plus its references: /home/box/.blood/default/share/skill/references/{language,errors,traps}.md
and look at /home/box/.blood/default/share/skill/examples/ (idioms.blood, cli/).
Stdlib and package signatures: /home/box/.blood/default/share/skill/std.sig and pkg.sig.
Also useful: `blood guide` and `blood guide perf`.
Every agent or sub-agent that writes Blood must read the skill before writing code.

If `blood` is not on PATH, use /home/box/.local/bin/blood (Blood 0.0.21).
Run `blood check`, `blood lint` and `blood test` after edits.

## Git
Local git only. Commits are unsigned (commit.gpgsign=false is set locally). No remote, no push, no PRs.

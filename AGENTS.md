This is a Blood package (`package.blood` + `.blood` files): bloody-lanczos, a Lanczos3-only PNG resizer.

## before writing any Blood
Read the Blood skill first, in full. It ships with Blood, under the Blood install directory
(by default `~/.blood`): `default/share/skill/SKILL.md`,
plus its references `default/share/skill/references/{language,errors,traps}.md`,
and its examples `default/share/skill/examples/` (idioms.blood, cli/).
Stdlib and package signatures: `default/share/skill/std.sig` and `pkg.sig`.
Also useful: `blood guide` and `blood guide perf`.
Every agent or sub-agent that writes Blood must read the skill before writing code.

Blood 0.0.21 is the version this was built with. If `blood` is not on PATH, add the directory
that holds it (the installer uses `~/.blood/bin`).
Run `blood check`, `blood lint` and `blood test` after edits.

## git
Commits are unsigned (commit.gpgsign=false is set locally).

# Rulesets

GitHub doesn't apply these files by itself: they're the record of what's configured in
Settings → Rules → Rulesets, and can be imported there (New ruleset → Import a ruleset).

`main.json`: changes reach `main` only through pull requests (no approval required: a
solo maintainer can't approve their own), the `server`, `web` (test.yml) and `Autofix`
(autofix.yml) checks must pass, no force pushes, no deletion. Repository admins may merge a
pull request past failing checks, but can't push to `main` directly.

## What & why
<!-- 2–3 sentences: what changed and why it's needed. -->

**Ticket:** <!-- link, or "No ticket: <reason>" -->
**Type:** <!-- feature | fix | refactor | docs | chore -->

## Changes
<!-- List every change, including small ones. For each, say what changed and WHY,
     especially code choices a reviewer might question (why this approach, why not the
     obvious alternative). Flag anything not required by the ticket. -->
- **<change>:** <why>

## Evidence it works
<!-- Required before requesting review. Show the change working, not the original problem.
     - Passing CI run: <link>
     - Screenshots: include where they apply (UI, dashboards, telemetry),
       otherwise write "Screenshots: N/A, <reason>"
     - What you ran and where (local / sandbox / staging)
     - What you did NOT test, and why -->

## Risk & rollback
- **Blast radius:** <!-- what breaks if this is wrong -->
- **How to revert:** <!-- e.g. "revert this PR", "redeploy previous tag" -->
- **Deploy order / companion PRs:** none

- [ ] I reviewed my own diff and removed unrelated changes
- [ ] CI is green
- [ ] Docs/runbooks updated (link: <url>), or not needed

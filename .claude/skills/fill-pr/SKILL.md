---
name: fill-pr
description: Automatically fills out the repository's pull request template using git diffs, commit history, interactive testing questions, and optionally creates/pushes the PR on GitHub.
---

# Pull Request Auto-Filler Skill

## Objective
Generate a completed PR description by reading the project's actual PR template file, analyzing local git context, interviewing the user for testing/evidence details, and optionally pushing and submitting the PR via GitHub CLI (`gh`).

---

## Instructions

1. **Locate PR Template**
   - Check the root directory or `.github/` folder for `PULL_REQUEST_TEMPLATE.md` (or `.github/PULL_REQUEST_TEMPLATE.md`).
   - Read the exact file content so you use the latest live version as your structural blueprint.

2. **Gather Repository Context**
   - Run `git status`, `git log origin/main..HEAD`, and `git diff origin/main..HEAD` to evaluate all code changes.
   - Look for ticket references (e.g., `JIRA-123`, `GH-456`) in branch names or commit messages.

3. **Interactive Evidence & Risk Discussion**
   - Ask concise questions to populate the **Evidence it works** and **Risk & rollback** sections:
     1. **Evidence:** What did you run and where (local, sandbox, staging)? What is the link to the passing CI run? Are there screenshots to include (UI, dashboards, telemetry), or should they be marked `Screenshots: N/A, <reason>`? What was intentionally not tested, and why?
     2. **Risk & rollback:** What is the blast radius if this is wrong, how is it reverted, and are there companion PRs or a required deploy order?
     3. **Docs:** Were docs or runbooks updated? If so, get the link.
   - Do not accept evidence of the original problem as evidence the change works; ask for proof the change works.

4. **Populate and Present Output**
   - Combine the git context and user responses to populate the template loaded in Step 1.
   - **Type:** Pick the single appropriate value.
   - **Ticket:** Fill in detected ticket IDs/URLs, or write `No ticket: <reason>`.
   - **What & why:** 2-3 sentences, not a restatement of the diff.
   - **Changes:** List every change from the diff, including small ones. Each entry says what changed and why, especially for code choices a reviewer might question. Flag anything not required by the ticket. Do not invent a rationale: if the why isn't clear from the diff, commits, or the user's answers, ask.
   - **Evidence & Risk:** Map user responses into those sections as given.
   - **Checklist:** Pre-check (`[x]`) items verified by repository state. Only check the docs item if a link was provided.
   - **Always display the fully populated PR description inside a clear Markdown code block for user review.**

5. **PR Submission Prompt & Execution**
   - After displaying the Markdown, ask the user if they would like you to automatically push the branch and open the PR on GitHub.
   - **If the user confirms:**
     1. Push the current branch to origin: `git push -u origin HEAD`
     2. Create the pull request using GitHub CLI:
        ```bash
        gh pr create --title "<PR_TITLE>" --body-file - << 'EOF'
        <INSERT_COMPLETED_PR_MARKDOWN>
        EOF
        ```
     3. Output the returned PR URL.
   - **If the user declines:** End the process so they can copy/paste the generated template manually.

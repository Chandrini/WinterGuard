# WinterGuard | From a clean checkout to a reviewed AWS demo

Team Kaizen · 17 December 2026 · WinterGuard is the label on the new roadmap for Methane Frost. Adapt names to your repo. This starter contains policy, workflow and one illustrative observation contract. It contains no cloud credentials, infrastructure stack, physical model or live application.

## First shared hour

1. Choose four owners in the order defined in docs/PLAN.md. One person coordinates the integration branch, one different person signs off on release. Check repo visibility, credit eligibility and event rules before putting data or costs at risk.
2. Start a new GitHub repository or make a branch in the existing one. Extract into a temporary directory. Compare any existing AGENTS.md, CLAUDE.md, HANDOFF.md, .github and .gitignore before integrating. Preserve unrelated instructions and prior evidence. Use the contents of WinterGuard/ at repository root. Include dotfiles.
3. Review this kit before running it. Use Git and Python 3.12 with the standard library. From the root, run the following commands after replacing the four usernames. The generator refuses to overwrite an existing CODEOWNERS file. In that case merge the patterns manually. Team members must have write access for code ownership.

       python tools/owners.py NETWORK_USER THERMAL_USER CLOUD_USER WEB_USER
       python tools/check.py
       git status --short

   Stage only reviewed paths with git add -- PATH. Review git diff --cached and repeat the check after staging. Its scan covers tracked working files and a few key formats only. Pair with dedicated secret scanning before the first push and on history. Never include working credentials or confidential site exports. No AWS sign-in is needed.
4. In a fresh repo bootstrap the policy and example on an agreed initial commit after team review. In an existing repo use a PR. Run Actions once so the status name is visible. Apply docs/PROTECTION.md before normal work. Test that an unreviewed sample PR cannot merge, a changed commit resets approvals and a failing check blocks merge.
5. Everyone pulls the same baseline, runs the test, and explains the units in contracts/observation.json. Agree on the next boundaries in contracts/README.md and pre-approve a narrow issue for each owner. A fixture proves compatibility only.
6. Build one offline scenario before AWS. Read docs/RELEASE.md together before granting anyone AWS access. The included workflow has no deploy job.

## Daily Git sequence

Use one short branch per task. Example in a clean checkout after replacing the branch name and paths as appropriate.

    git switch main
    git pull --ff-only
    git switch -c feature/p2-network
    git status --short
    python tools/check.py
    git add -- physics/network docs/progress/network.md
    git diff --cached
    python tools/check.py
    git commit -m "Add network balance and document checks"
    git push -u origin feature/p2-network

Open a PR to main. Fetch origin and merge origin/main into the branch when needed. Review conflicts with the other owner. Run tests again. Never resolve by blindly accepting an agent's entire file. Merge reviewed small PRs throughout the day. Test the integrated main revision before promotion.

## Agent setup

Each person uses their own subscription and local clone. Install the official client for [Codex](https://developers.openai.com/codex/) or [Claude Code](https://code.claude.com/docs/en/quickstart), then sign in with the corresponding personal subscription. Start at the repository root. Use an isolated development environment with no AWS profiles, SSH agent forwarding, deployment tokens, cloud metadata or production database access. A separate release session must not be accessible to agents.

- Plus users, launch Codex CLI with `codex --sandbox read-only --ask-for-approval on-request`. After human approval for a scoped task, use a clean workspace with `codex --sandbox workspace-write --ask-for-approval on-request`. Verify sandbox support locally. Workspace write can affect more than one folder.
- Pro users, launch Claude Code with `claude --permission-mode plan`. Check /memory for the shared files. Switch to default permission mode only after approval. Review each write or shell request. Decline broad persistent permissions. Both clients can use editors instead with equivalent restrictions.
- AGENTS.md and CLAUDE.md reduce drift. ChatGPT and Claude browser chats have no guaranteed access to a local checkout. Attach current sanitized files if using web chat. Do not enable cloud automation just to share context.

### Paste at session start

> I am member [1–4], on issue [ID], branch [name]. Read the shared instructions, current contracts, handoff and my progress log. State the active scope, files you propose to change, dependencies, tests, rollback and hazards. Plan only until the specific change is approved. Use synthetic data. No cloud access, deploy, push, merge, credentials, destructive operation or edits outside the approved scope. After approval run only agreed local tests. Report exact evidence and update my progress file. On compaction reload the documents and check the actual diff. Never infer an approval from a summary.

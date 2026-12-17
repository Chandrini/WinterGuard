# Put real gates behind the written policy

## Before inviting writers

- Use personal GitHub logins with MFA. Assign minimum repository access. Review permitted GitHub Apps and token scopes. No shared PAT or AWS keys. Keep a clean local workspace with synthetic data. Protect company, location, student, staff and billing details from public release.
- Check repository plan and visibility. GitHub Free supports protected branches for public repositories. Private repositories need an eligible plan. If unavailable, retain one trusted writer and use fork PRs where supported or reviewed patches. Do not claim technical enforcement or expose private code just to unlock a feature. Before public release examine all branches and history for secrets and dataset rights.
- Generate and verify .github/CODEOWNERS with four real usernames. GitHub uses the last matching pattern. An approval by any one matching owner can satisfy ownership. A separate required count of two reviewers does not guarantee both named specialists reviewed. Manually verify area coverage. Check a test PR against main. Review CODEOWNERS itself and policy file changes.

## GitHub settings to apply manually

1. Settings → Actions → General. Default token read-only, no workflow-created approvals, restrict actions to reviewed sources, require full SHA pins where supported. Use disposable GitHub-hosted runners. Require review for outside contributor runs. Never give untrusted builds secrets. Consider GitHub Actions billing even before AWS.
2. Settings → Rules → Rulesets or Branches. Target main. Require PRs, two approvals, code-owner review, stale approval dismissal, resolved conversations and up-to-date passing checks. Select winterguard-starter after its first run. Block force pushes and deletion. Apply to admins, no routine bypass. Avoid creating an unavoidable sole reviewer who also authors changes. Limit who can dismiss reviews. Protect release branches and tags used for deployments too.
3. Enable secret scanning and push protection where available, alerts on dependency vulnerabilities and review of lockfile changes. Add an approved full-history secret scanner and run locally before pushing. Generic patterns in tools/check.py are incomplete. It reads tracked working files, not staged blobs, Git history, generated bundle contents or untracked files. Review the staged copy independently. Never bypass a warning to rush submission.
4. The starter CI has no credentials, run-time infrastructure or deploy paths. As modules land add required solver tests, API and authorization tests, schema checks, web build with a locked dependency graph, browser tests, secret/dependency scanning and SAM validation. A passing starter test alone is insufficient. Protect the workflow and test code against removal. Use an organization-required trusted workflow if available. Verify the status source is the intended GitHub App.
5. If automating promotion later, use separate protected environments for staging and demo. Restrict deployment branches, require an independent deployment reviewer and prevent self-review and admin bypass where available. GitHub accepts one of the listed environment reviewers. A release must still have two PR approvals. Check plan availability, especially in private repositories. If a required environment gate is unavailable, keep deployment manual under a separate trusted person and record review externally. Manual sign-off is procedural, not an enforced two-person lock.
6. For GitHub OIDC grant id-token: write only on a trusted deployment job. Restrict the AWS trust condition to the expected audience and the exact repository and environment subject, e.g. repo:OWNER/REPO:environment:demo with the correct subject format for that repo. Restrict that environment to the approved protected ref. Use distinct roles for each environment. Never trust a wildcard org, fork or PR. Check immutable subject settings before configuring. No AWS keys stored in GitHub. No deployment workflow is shipped here.

## Access denial tests

- A PR cannot push directly to main. Editing an approved PR invalidates stale reviews. A failed required check blocks merging. Verify with a non-admin test contributor.
- A PR cannot assume a deployment role or read release secrets. A staging role cannot write demo tables. A runtime role cannot grant itself access or destroy databases.
- A user cannot read a different sector by changing the URL or body. Two reviewers submitting the same incident version cannot both win. Revoked assignments fail immediately on the backend.
- Simulate a harmless flagged path in a disposable local repo. Never deliberately publish a secret. If a key leaks, revoke it first, then investigate usage, sanitize logs and coordinate history cleanup.

## Official references

- [Protected branches](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/about-protected-branches)
- [CODEOWNERS](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/about-code-owners)
- [Deployment environments](https://docs.github.com/en/actions/reference/workflows-and-actions/deployments-and-environments)
- [GitHub OIDC with AWS](https://docs.github.com/en/actions/how-tos/secure-your-work/security-harden-deployments/oidc-in-aws)
- [Secure Actions](https://docs.github.com/en/actions/reference/security/secure-use)
- [Push protection](https://docs.github.com/en/code-security/secret-scanning/introduction/about-push-protection)
- [IAM practices](https://docs.aws.amazon.com/IAM/latest/UserGuide/best-practices.html)
- [Claude memory](https://code.claude.com/docs/en/memory) and [permissions](https://code.claude.com/docs/en/permissions)
- [Codex instructions](https://developers.openai.com/codex/guides/agents-md/) and [CLI](https://developers.openai.com/codex/cli/reference/)

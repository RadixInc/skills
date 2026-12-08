# ADR-20261208: Claude Approves on L2 and L3 Repositories

## Status

Accepted

## Context

L2 and L3 repositories use pull-request review to enforce that a change has at least two participants before it merges. Claude code review already acts as one participant for finding defects, but before this decision it could only comment. For low-risk paths, a passing Claude review can provide the second seat and reduce review latency.

This is an authorization decision because it changes who may approve a pull request. The policy must make clear when Claude can approve, when Claude can only comment, and which rule wins when a change touches multiple paths.

## Decision

Use `.claude/approvals.yml` as the source policy. Rules are evaluated from top to bottom for each changed path. The first matching rule wins for that path. Overrides are scoped to the rule that matched; an override in the catch-all rule cannot change the verdict for a protected-path rule.

If a pull request touches paths with different verdicts, the most restrictive verdict applies to the pull request. A verdict where Claude only comments is more restrictive than one where Claude approves. More required human seats is more restrictive than fewer seats.

Protected paths appear before the catch-all rule. For those paths, Claude only comments and two approval seats remain required. For all other paths, the default is that Claude comments and two seats are required; when `claude/code_review = pass`, Claude may approve and one seat is required.

## Protected Path Rationale

Protected paths are files and directories where an LLM approval could raise the risk of self-authorization, credential exposure, dependency compromise, infrastructure changes, or changes to the review policy itself. They include review configuration, CI, dependency manifests and locks, package-manager configuration, environment files, database migrations and SQL, infrastructure and deployment configuration, Docker and compose files, build files, auth-related paths, security paths, and autonomy-level configuration.

The policy lists both root-level and nested forms where needed because `**/name` glob behavior differs across implementations. Root files such as `package.json`, `AGENTS.md`, `.env`, `.npmrc`, and `.claude/approvals.yml` must be protected even if the glob engine does not treat `**/` as matching zero directories.

## Threat Model

The main threat is that a malicious or mistaken change causes Claude to approve a pull request that should require a human reviewer. Examples include modifying the approvals policy, weakening CI, adding a vulnerable dependency, changing package-manager behavior, introducing secrets through environment files, altering auth or security code, or changing deployment and infrastructure behavior.

The mitigation is to keep those paths in the protected rule, evaluate that rule before the catch-all rule, scope overrides to their own rule, and validate representative root and nested protected paths in CI.

## Consequences

Low-risk path changes can merge with a passing Claude review and one human seat. Sensitive changes still require two seats and Claude only comments. New dependency ecosystems or deployment mechanisms must be added to the protected list before they can rely on this policy.

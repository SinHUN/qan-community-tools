# Contributing

This is an independent community project under private initial development.
Public distribution and the proposed MIT license await explicit maintainer approval.
Do not treat the absence of a license as an open-source license grant.

Use Python 3.11+ and install with `python -m pip install -e ".[dev]"`.
Run `python -m ruff check src tests`, `python -m ruff format --check src tests`
and `python -m unittest discover -v` before proposing a change. Ruff and the build
frontend are pinned development-only dependencies; the installed toolkit has no
runtime dependencies. Use `python -m build` to create local wheel/source archives;
inspect them before any separately authorized publication.
Tests must remain offline by default. Live tests require `QAN_TOOLS_LIVE=1` and should use a small,
explicit block range. Never scan the entire chain as a development prerequisite.

Keep library behavior separate from CLI presentation. Use exact integer arithmetic
for chain amounts, explicit UTC timestamps and documented null/error behavior.
Include focused tests for meaningful behavior changes and update the schema/docs
when user-visible behavior changes. Avoid runtime dependencies unless justified.

Before adding a capability, verify supported official API methods, live response
semantics and current explorer overlap. Prefer meaningful bulk export, aggregation
and repeatable analysis over single-request wrappers. Record verification failures
and uncertain coverage honestly. Never guess endpoints or claim full network/account
coverage from a discovered subset.

All network features must be read-only. Do not add wallet connections, transaction
signing/submission, key handling, telemetry or credentials for initial public
TestNet access. Do not send sensitive information in issues or test fixtures.

Keep changes focused with precise English Conventional Commit messages. Review
staged files for secrets, personal details, generated data and local configuration.
Do not change visibility, publish packages/releases, or rewrite shared history
without explicit maintainer authorization.

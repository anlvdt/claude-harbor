# v0.4.1 patch verification

Local candidate, build 5. No tag or GitHub release published by this patch.

## Fixed regressions

- Empty managed conversation chains are skipped with an audit warning and fail fresh verification. A nonempty prior chain with an empty main segment remains valid.
- Repeated explicit imports add destinations to existing consent. Earlier record permission metadata changes in the same rollback transaction; ordinary sync does not widen sharing. Existing narrower record restrictions and previously unrestricted groups retain their semantics. Tombstones remain respected. Permission changes never bypass blocked profiles, including earlier destinations outside the current import scope.
- Organization destinations remain pinned within a transaction. Genuine identity configuration, organization availability and sync selection changes still abort, including changes after writes.
- Every identical duplicate transcript has its session companions verified, including missing or damaged companions.
- Installation copies and verifies a staged bundle before replacing the installed app. Copy failures, repeated attempts and swap failures preserve the working installation; failed rollback retains recovery bundles.

## Validation

- 183 Python unittest cases passed using temporary profile stores and injected filesystem/process failures.
- Native backend/process/UI contract tests passed.
- Native account form tests passed.
- Localization tests passed for 16 backend error codes.
- Apple Silicon app built; independent checks passed for bundle metadata, exact runtime source bytes, ad-hoc signature, ZIP contents/permissions and SHA256 sidecar.
- No real profile synchronization, history import, clone repair or credential changes were performed.

Regression coverage: `test_sync_patch.py`, `test_org_binding.py`, `test_verify_duplicates.py`, `test_install.py`, plus the existing suites. Existing legacy-launch changes in the workspace were preserved and included in validation.

## Local installation

The verified 0.4.1 build 5 candidate was installed at `~/Applications/Claude Harbor.app`. The prior bundle was retained at `~/Applications/Claude Harbor.previous.app`. Installed runtime bytes/signature were independently verified and the profile registry remained byte-identical. Reopen the manager to load the new version.

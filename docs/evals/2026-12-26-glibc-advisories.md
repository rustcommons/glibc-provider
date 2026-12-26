# glibc advisory baseline evaluation — 2026-12-26

The [reviewed baseline](../../qualification/glibc-advisories.json) is the complete
case record for this read-only evaluation, not a claim of runtime qualification.

- Official source: Sourceware glibc gitweb, `https://sourceware.org/git/`, repository
  `glibc.git`; snapshot `0d6b48e799156de3c700aa651932cbd4ea4742a8`.
- Read and parsed all 55 `advisories/GLIBC-SA-*` files at that snapshot, checking
  their git blob identities. Resolved all 515 listed distinct fix commits
  (including release-branch backports) and their 107 distinct changed paths.
- Compared with 429 distinct archive source/header input paths from all 28
  supported releases, 2.17–2.44, joined to exact embedded targets and objects.
  Input-table SHA-256: `00b5ed2320150dc3de6d2b6bf5f74dd3bff1e428325c6b6fbe41a63269e094cb`.
- Result: 0 `embedded`, 55 `runtime-only`. Of these, 53 have a fix-file comparison;
  GLIBC-SA-2026-0008 (CVE-2026-5358) is explicitly rejected upstream, with no fixes;
  GLIBC-SA-2026-0035 (CVE-2026-146837, catopen) has no fix tags and is explicitly
  recorded as **Coordinator scope review (2026-12-26)**, bound to that blob:
  catopen is implemented in `libc.so` (`catgets/`) and is not among the startup
  or nonshared inputs.
  Neither no-fix record is presented as an automated fix-file comparison.
- Sourceware rate limiting was encountered during the initial sweep; bounded
  retry/backoff and sequential reads completed the fetch. The scanner retains
  TLS verification and refuses redirects off the official HTTPS origin.
- A fresh `check` against the resulting baseline found zero pending assessments,
  so it produced an empty issue report and performed no GitHub write.

Fixture tests separately exercise a real recorded `csu/init.c` match, a header
match, old pthread nonshared inputs, no overlap, malformed advisories, missing
inputs, changed baselines and mocked issue creation/update. Baseline tests
recompute each fix-based verdict against the current tables and recorded paths.
No real issue was created, no data regenerated, and no release was performed.
The scheduled issue writer still needs a default-branch run after merge.

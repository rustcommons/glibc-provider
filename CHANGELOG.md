# Changelog

Noteworthy changes to **glibc-provider-sources**, the library published from
`rustcommons/glibc-provider`. Dates below are the original crates.io publication
dates. Entries and versioned notes were backfilled on 2026-11-02 from source
tags, registry records and the linked validation evidence; they were not present
at the original source tags.

See the [versioned notes](https://github.com/rustcommons/glibc-provider/tree/main/docs/releases),
[GitHub Releases](https://github.com/rustcommons/glibc-provider/releases), and
[release policy](https://github.com/rustcommons/glibc-provider/blob/main/docs/RELEASE-PLAN.md#release-documentation-policy).

## [Unreleased]

### Repository

- Retry a newly created draft release's visibility for up to 60 seconds before
  reporting it missing. API errors, ambiguous tags and non-draft results still
  fail immediately; metadata, asset and published-release checks remain required.

- Added a weekly check of official glibc advisories against the recorded startup
  and nonshared object source/header inputs. New or changed advisories are
  reported in one review issue; embedded-input matches require provider review,
  while runtime-only fixes belong to the target distribution. The seeded
  advisory baseline is reviewed through PRs; no crate or provider changes.

- Refresh the OSS-Fuzz Rust builder to its 2026-12-15 registry digest, retaining
  nightly-2025-09-05. Repository-only fuzzing maintenance.

- Refresh seven Replay compiler image digests and requalify the rebuilt provider
  objects on linux/amd64. Repository-only maintenance; no crate data change.

- Re-pin `dtolnay/rust-toolchain` to the current heads of its per-version branches. The maintainer regenerated them, which left the old pins without branch history, and zizmor reported them as impostor commits. The installed toolchain versions are unchanged.
- Refresh the fuzz workspace lockfile (transitive cc, getrandom and r-efi updates). No product change.
- Accept valid release signatures from a non-expiring subkey even when an old
  sibling subkey has expired; keep accepting pre-expiry signatures from the old
  subkey.

- Sign release checksums with the Rust Commons OpenPGP release key before
  publishing, verify the pinned primary fingerprint and every listed asset,
  and attach `SHA256SUMS.asc`. Reject revoked signing keys; retain verification
  of signatures made before a signing subkey expired. Signing runs before Rust
  setup and third-party actions in the publish job. GitHub releases validate
  assets in a draft before publication and never replace existing files.

- Switched release provenance to the unified `actions/attest` action, preserving
  the subject files, provenance bundle and workflow-based verification policy.
  No crate or behavior change.

- Narrowed the publish job's credentials: nothing compiles in it. It repackages
  each crate without building (`cargo package --locked --no-verify`), compares it
  with the attested file, and only then requests the crates.io token, which exists
  only in the step running `cargo publish --locked --no-verify`. The release
  workflow's jobs no longer run for pull requests from forks. No crate or
  behavior change.
- Adopted the Rust Commons standard release pipeline: `Trusted publishing` now
  gates on an annotated tag, green CI on `main`, a dated changelog entry and
  release notes; packages the crate with an SBOM and `SHA256SUMS`; signs SLSA
  provenance; publishes after owner approval; creates the GitHub Release from the
  committed notes with the `.crate`, SBOM, `SHA256SUMS` and provenance bundle
  attached; and verifies crates.io, attestations and docs.rs. See
  [releasing](https://github.com/rustcommons/glibc-provider/blob/main/docs/RELEASING.md).
  No crate or behavior change.

### Security maintenance (repository only; no package change)

- CI jobs run on explicit `ubuntu-24.04` and `windows-2025` runner images instead
  of moving `-latest` labels; a later runner upgrade will be a deliberate change.

## [0.1.2] - 2026-11-19

### Fixed

- **A corrupt line delta no longer panics `Sources::parse` or `Sources::from_gzip`.**
  An empty delta operation, or a count that overflowed the base or insert
  position, now returns an error. Only corrupt or untrusted pack input was
  affected; the bundled pack was never affected. Found by the new fuzz targets.
  No other API, behavior, source pack, recorded tables or license changed.

### Security maintenance (repository only; no package change)

- Added cargo-fuzz targets for the gzip, pack, delta and table loaders, run by
  ClusterFuzzLite on PRs and weekly, and pinned the Replay container images by
  digest and cargo-deny to an exact locked build. The fuzz workspace is
  unpublished and adds no dependency to the crate.

- Moved the Replay images to `qualification/replay-images.json` and added a
  monthly workflow that proposes new image digests for review, never merging them.

- Reduced Dependabot version updates to monthly with two open PRs per ecosystem;
  kept immediate advisory-driven security updates and core checks, skipped heavy
  bot qualification jobs, and canceled superseded PR runs.

- Added pinned Actions, dependency update and security checks, Scorecard reporting,
  and an owner-approved Trusted Publishing route for future crate releases. No
  crate, binary, source-pack or runtime change is included.

### Documentation (repository only; no package change)

- Added an architecture/data-flow diagram to the maintenance guide, separating
  maintainer recording, the published source-only library and local object builds.
- Added this changelog, versioned release notes and release-documentation policy
  navigation, plus a stdlib-only release-documentation checker and dedicated CI
  workflow. These repository edits do not replace either published archive.

[Versioned notes](https://github.com/rustcommons/glibc-provider/blob/main/docs/releases/v0.1.2.md)
identify the source tag and bounded validation evidence.

## [0.1.1] - 2026-11-01

### Fixed

- **The packaged README now describes a published library and gives usable setup.**
  The 0.1.0 README said the crate was not published, used relative links to excluded
  guides, and showed collector commands with an invalid hash placeholder and no
  `--bin`. Version 0.1.1 provides Rust 1.90 prerequisites, a complete non-writing
  example and absolute guide links; regeneration instructions live in the
  maintained guide.
- **Documentation-only patch:** no exported API, behavior, source pack, recorded
  tables, accepted differences or license change. Existing downstream 0.1.0 locks
  need no update for provider behavior; resolve 0.1.1 to obtain its packaged README.

[Versioned notes](https://github.com/rustcommons/glibc-provider/blob/main/docs/releases/v0.1.1.md)
include the exact released commit and bounded validation evidence.

## [0.1.0] - 2026-10-13

### Added

- **First published source-input library for x86_64 glibc 2.17–2.44.** Read source
  files, generated/installed headers, compile commands, builder defaults and
  object/library metadata for startup objects and nonshared archives. Consumers
  can extract inputs to new directories and build providers locally.
- **Std-only Rust API and embedded pack:** no external Rust dependencies; the
  library decodes the roughly 4.7 MB source pack and verifies its hashes without
  invoking a compiler or external decompressor. Rust 1.90 is the minimum.
- Included public definitions for eight shared libraries so downstream source
  providers can generate link stubs without shipping glibc binaries, and reviewed
  object-comparison differences. Maintainer collection/replay tools are unpublished.

### Known documentation defects

- The immutable 0.1.0 packaged README has the status, guide-link and collector
  command defects described under 0.1.1. Use the corrected maintained guides or
  0.1.1 README; this backfill does not rewrite 0.1.0.

[Versioned notes](https://github.com/rustcommons/glibc-provider/blob/main/docs/releases/v0.1.0.md)
separate the historical source and validation record from current guides.

[Unreleased]: https://github.com/rustcommons/glibc-provider/compare/v0.1.1...main
[0.1.1]: https://github.com/rustcommons/glibc-provider/compare/v0.1.0...v0.1.1
[0.1.0]: https://github.com/rustcommons/glibc-provider/tree/v0.1.0

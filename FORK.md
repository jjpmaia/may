# jjpmaia/may — fork notes

This fork tracks [dannymcc/may](https://github.com/dannymcc/may) and adds
João's own changes on top.

## Branches

- `main` — mirror of upstream `main`. Never commit here.
- `joao` — what runs in production. Upstream releases are merged into it,
  and every change of ours arrives as a pull request into it.

## Image

`.github/workflows/joao.yml` tests every pull request into `joao` and, on push
to `joao`, publishes `ghcr.io/jjpmaia/may:joao` (also tagged `latest` and
`joao-<sha>`). Upstream's `docker.yml` is left untouched so that it never
conflicts on merge.

## Updating from upstream

1. Sync `main` with `dannymcc/may` (GitHub "Sync fork" button, or
   `git fetch upstream && git push origin upstream/main:main`).
2. Open a pull request `main` → `joao`, resolve conflicts if any, let the
   tests pass, merge.
3. Back up `/data/may.db` before pulling the new image: migrations run on
   start-up.

## Fork changes

Keep fork-only code in new files where possible (new templates, blueprints,
static files) so upstream merges stay clean. Schema changes go in their own
Alembic migrations.

| Change | Status | Offered upstream |
|---|---|---|
| Own image workflow (`joao.yml`) | done | no (fork-only) |

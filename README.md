# MusicOps

MusicOps is the Yggdrasil-side control plane for an authorized personal music
library. It owns all library reads and writes, downloads, lyrics, translation,
STT, temporary files, approvals, the operation ledger, and Navidrome checks.

Use the enrolled HTTPS client for the current environment. No endpoint accepts
file uploads; paths refer to the server library.

## HTTP Surface

Start with authenticated `GET /protocol?topic=start`. Follow one relevant
topic or the direct lookup contract. Use compact contracts for selected
actions and follow their full links for nested definitions. The execution
topic covers submission, observation, recovery and approval. The original
`GET /protocol` still supplies the integrated protocol and links to start.
Guidance and owner preferences do not grant permission or override live policy.
Optional server setting `MUSICOPS_HELP_FILE` points to a private, read-only UTF-8
JSON object mapping topic names to advice strings. Keep it outside the repository,
image and public endpoints. Loaded at startup, served only on the corresponding
authenticated topics; invalid configuration fails startup. Omit for generic help.

Operation and batch item `summary` fields explain retained evidence, not new live
checks. In particular, check `results[].index` even for failed or uncertain batches;
an accepted scan does not verify visibility. Use the original operation or request
ID after disconnect. Discovery examples are illustrative, not authorization.

```text
GET  /health/live
GET  /health/ready
GET  /actions
POST /operations
GET  /operations/{id}
POST /operations/{id}/cancel
GET  /approvals/{id}
GET  /approvals/{id}/review
POST /approvals/{id}/execute
```

Health and review pages are public. Every action, operation, approval metadata,
and execution endpoint requires the bearer token. A review URL is a random,
read-only capability and cannot execute an approval; the execute endpoint
always authenticates the token.

Operations are durable and asynchronous. Stable request IDs prevent duplicate
side effects. In `strict`, library mutations return an immutable server preview
and require one explicit approval. In `personal_auto`, they save the same
mutation snapshot and execute directly. Execution rechecks current hashes and
reports each item in both modes.
`library.delete` is permanent.

Large lyrics, images, transcripts, and provider payloads are summarized by
default. See [docs/actions.md](docs/actions.md) and
[docs/approval.md](docs/approval.md) for the HTTP contracts. The agent-facing
manual is [.agents/skills/music-manager/SKILL.md](../.agents/skills/music-manager/SKILL.md).

## Test

```bash
PYTHONPATH=src pytest -q
```

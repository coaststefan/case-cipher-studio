# Case Cipher organic marketing worker

Runs on the existing Windows computer at no added service cost. Requires Python 3.12, FFmpeg, Pillow and tzdata. The computer must be on and the owner signed in for rendering and refills; already queued Buffer posts publish independently. Task Scheduler catches up at sign-in. This is not a continuously available cloud server.

## What runs

- Fourteen procedural, original mini-cases per Monday-start week, each with a challenge PNG, solution PNG, 1080×1920 H.264/AAC MP4, puzzle JSON and validation record.
- Three formats: uniquely placed evidence words, fully specified letter-shift ciphers, and unique badge deductions. All examples are fictional and are not represented as excerpts from the book.
- Worker at 08:10 and 20:10 Eastern, plus sign-in. Target slots are noon and 19:00 Eastern. Existing scheduled/sent posts count toward the two-post daily target. Fill up to ten queued posts per channel, including existing posts, within Buffer Free's ten-post cap.
- Only the explicitly configured Case Cipher TikTok, Instagram and YouTube channels can receive posts. Paused, locked, disconnected, reminder-based and Instagram personal channels are excluded. No Pinterest API writes exist in this worker.
- SQLite WAL ledger, unique content hashes, process lease, media hash checks and an intent journal persisted before each post mutation. A lost write response is reconciled against Buffer before another post is sent. Unresolved outcomes block that channel; they are never retried blindly.
- HTTP failures defer to Task Scheduler recovery or the next run. Rejected posts remain visible for diagnosis. There is no paid retry service or API-credit purchase. Per-run and rolling 30-day request budgets stop calls before our conservative local limits; Buffer's account-wide rate limits still apply.
- Daily Markdown reports distinguish missing metrics from zero. Buffer post metrics are experimental. Website traffic and Amazon outbound clicks remain unavailable because the existing site deliberately has no tracking.

## Setup on this computer

From the CaseCipherMarketing workspace:

```powershell
python -m pip install --target .deps -r site/marketing/requirements.txt
powershell -ExecutionPolicy Bypass -File site/marketing/connect-buffer.ps1
powershell -ExecutionPolicy Bypass -File site/marketing/install-task.ps1
powershell -ExecutionPolicy Bypass -File site/marketing/run.ps1
```

Create a personal key at https://publish.buffer.com/settings/api. The hidden setup prompt encrypts it using Windows DPAPI for the current user. Only that Windows account can decrypt the stored value; plaintext exists briefly in the child process environment. Never paste the key into chat or commit it. The separate official ChatGPT Buffer OAuth connection does not supply a credential to unattended local scripts.

Setup identifies the organization from channel handles `casecipher` or `casecipherstudio`, confirms Free-sized account limits, and enables only eligible channels. The worker enrolls newly connected eligible Instagram/YouTube profiles with those exact normalized handles in the same organization. A different handle requires explicit configuration; unrelated accounts are never selected.

Runtime data is under `marketing/runtime/` and ignored by Git: encrypted key, config, database, media, reports. Back up the ledger with SQLite's backup API; do not copy a live WAL database alone or reset the ledger. Preserve it when reinstalling to retain duplicate protection. Source code contains no credentials.

## Operations

```powershell
# Read-only account/channel inspection
powershell -ExecutionPolicy Bypass -File site/marketing/run.ps1 inspect
# Generate assets without contacting Buffer
powershell -ExecutionPolicy Bypass -File site/marketing/run.ps1 generate
# Rebuild local report
powershell -ExecutionPolicy Bypass -File site/marketing/run.ps1 report
# Pause future refills (does not remove already queued posts)
Disable-ScheduledTask -TaskName CaseCipher-Organic-Marketing
```

Publishing also stops when `runtime/config.json` has `enabled: false`. To resolve an unknown write, first inspect all Buffer posts for its exact case marker; record the confirmed remote post ID. Never delete an unknown ledger entry merely to force a retry. Existing unrelated posts must never be deleted or rescheduled.

Local validation: `python -m unittest discover -s site/marketing -v` with the `.deps` folder on PYTHONPATH. GitHub Actions runs the same tests on changes; CI does not publish and has read-only repository permissions.

The explicit `smoke` command schedules one real original video three minutes ahead for an end-to-end publishing check. It counts existing posts toward the same queue/daily limits and is never run automatically by Task Scheduler.

## Verification status

See `DEPLOYMENT.md` for the current observed results. Passing mocked tests is not proof of a working Buffer upload, scheduled post or TikTok delivery. Operational status requires those live checks and a verified recurring execution.

# Team workflow (read before your first commit)

Three people, three folders, one `main` branch that always runs. The rules below exist so nobody
overwrites anyone else and integration never surprises us.

## 1. Golden rules

1. **Stay in your folder.** Sohan edits only `data_engine/`, Siddharth only `backend/` (plus root files), Aditya only `frontend/`.
   Need something changed in someone else's folder? Open a GitHub issue and assign them.
2. **Contracts are law.** Everything that crosses a folder boundary is defined in `contracts/`.
   If you need a new field, open a PR that changes `contracts/` only, label it `contract-change`,
   and get approval from **both** other teammates before merging. Then update your code in a separate PR.
3. **`main` always runs.** Never push directly to `main`. Every change is a PR from a branch.
   Before opening a PR: `make test` passes and `make run` starts.
4. **Small PRs, merged fast.** Aim for one PR per 1–2 hours of work. Review within 15 minutes.
5. **Pull often.** Run `git pull --rebase origin main` at least every hour and always before opening a PR.
6. **Never commit** `.venv/`, `data_engine/out/*`, `*.db`, `.env`, `node_modules/`, or files over 5 MB.

## 2. Branches and commits

- Branch name: `<area>/<short-task>`, e.g. `data/simulator`, `backend/robust-z`, `frontend/night-lighting`.
  Areas: `data`, `backend`, `frontend`, `contracts`, `docs`.
- Commit message: `<area>: <what changed>` in the present tense, e.g. `backend: add robust z-score detector`.
- One branch per task. Delete it after merge.

## 3. The PR loop (copy this exactly)

```bash
git checkout main && git pull --rebase origin main
git checkout -b backend/robust-z
# ... work, commit often ...
git add backend/ && git commit -m "backend: add robust z-score detector"
git pull --rebase origin main          # resolve conflicts now, not later
make test && make check
git push -u origin backend/robust-z
# open the PR on GitHub, fill the template, request one reviewer
```

Review rule: **one approval from either teammate** for folder PRs; **two approvals** for `contract-change`
PRs and for edits to shared root files (`Makefile`, `requirements.txt`, `README.md`, `.github/`).
The author merges with **Squash and merge** after approval, then posts "merged: <PR title>" in the team chat.

## 4. Shared root files

`Makefile`, `requirements.txt`, `.gitignore`, `README.md` and `.github/` are frozen after hour 1.
If one must change, Siddharth makes the change (he is the integration lead) in a
`docs/` or `contracts/`-style PR with two approvals.

New Python dependency? Ask in chat first; the integration lead adds it. Everything must install
offline from a pre-downloaded wheel cache, so add dependencies before the event, not during the demo.

## 5. Working against mocks (nobody waits for anybody)

| You are | Until the real thing lands, use |
| --- | --- |
| Aditya | `?mock=1` mode, which reads `contracts/fixtures/*.json` through `frontend/js/net.js` |
| Siddharth | The stub `Detector` in `data_engine/models/detector.py`, `contracts/fixtures/readings_sample.csv`, `night_level1.json` |
| Sohan | The stub `World` in `backend/app/game/world.py` (for RL); validate outputs with `make check` |

When the real piece is merged, switch over and delete your temporary shims in the same PR.

## 6. Checkpoints (everyone on a call, 15 minutes)

| Hour | Tag | Gate (must be true before tagging) |
| --- | --- | --- |
| H1 | `v0-contracts` | Repo cloned by all three; `make setup`, `make run` work; contracts reviewed and agreed |
| H4 | `v1-pipeline` | `make data` builds the DB; Siddharth serves real `/api/zones` and `/api/readings`; golden test runs; Aditya's map walkable in mock mode |
| H9 | `v2-tier1` | Level 1 playable through the real backend; console shows readings, anomalies, recommendations, savings. **Brief met.** |
| H14 | `v3-tier2` | Night lighting, Levels 2–3, live link game → console, dawn report |
| H18 | `v4-freeze` | Levels 4–5, AI ghost warden, Monte Carlo + RL pages. **Feature freeze: bug-fix PRs only after this.** |

Tag from `main` after the gate passes: `git tag v2-tier1 && git push origin v2-tier1`.
The demo laptop always runs a tag, never a branch.

## 7. If something goes wrong

- **Merge conflict in your own folder:** you resolve it. In someone else's folder: stop, ask them.
- **`main` is broken:** whoever merged last reverts their PR immediately (`Revert` button on GitHub), then fixes on a branch.
- **Blocked for more than 20 minutes:** say so in chat with the issue link. Switch to the mock and keep going.
- **Running behind at a checkpoint:** cut scope using the "cut first" column in the plan, never the Tier 1 items.

## 8. Issues and labels

Labels: `sohan-data`, `siddharth-backend`, `aditya-frontend`, `contract-change`, `bug`, `blocked`, `tier-1`, `tier-2`, `tier-3`.
Use the GitHub Project board with three columns: To do · Doing · Done. One card per PR-sized task.

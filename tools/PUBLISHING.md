# Publishing the website

A merge to `main` is publication: GitHub Pages serves it at once.

## Before

1. Work on a local branch. `python3 tools/test-website.py` is green.
2. `python3 tools/preview.py --host <home network address>` shows the pages and lists the changed addresses.
3. The owner says yes to this batch. Without it: no push, no pull request.
4. Claims: the Hub's commit is pushed first, then copied again
   (`python3 tools/claims.py copy --hub <Hub checkout> --commit <commit>`, without `--preview`).

## After

Read the served pages and compare them with the preview. A merge alone is not "published".

## Back to the last approved version

For something wrong that is already live. It needs no new yes; the owner is told within the hour.
It only goes back: new words still need a yes.

    git fetch origin && git switch -c back origin/main
    git revert --no-edit -m 1 <merge commit of the bad batch>   # without -m 1 for a single commit
    python3 tools/test-website.py
    git switch main && git merge --ff-only origin/main && git merge --no-ff back && git push origin main

No forced push. The vote commits (`roadmap/votes.json`) stay. Then read the served pages.

## The lock on `main`

When `main` is protected (a reviewed pull request and a passed check), the vote sync
(`.github/workflows/roadmap-voting.yml`) still pushes `roadmap/votes.json` by itself: GitHub Actions needs
a bypass in the rule. This is a setting in the GitHub project, not a file here.
The way back above then goes through a pull request too.

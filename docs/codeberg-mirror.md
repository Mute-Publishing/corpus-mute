# Codeberg mirror

GitHub (<https://github.com/Mute-Publishing/corpus-mute>) is the main repository. Its `main` branch is copied to
<https://codeberg.org/Mute/Corpus-Mute> after every push by `.github/workflows/mirror-codeberg.yml`.

- **Make code changes on GitHub only.** If someone commits on Codeberg, the mirror run fails instead of deleting their work.
- Only `main` is copied. Issues are separate on each site; the project's task list is on Codeberg.
- Codeberg does not allow mirrors that pull from other sites, so GitHub has to push.
- To run it by hand: GitHub > Actions > "Mirror to Codeberg" > Run workflow.

## Access

The workflow signs in with an SSH deploy key that can only write to this one Codeberg repository.

| Part | Where |
|---|---|
| Public key | Codeberg > Corpus-Mute > Settings > Deploy keys, with write access |
| Private key | GitHub > corpus-mute > Settings > Secrets and variables > Actions, `CODEBERG_DEPLOY_KEY` |

To replace the key: `ssh-keygen -t ed25519 -N "" -f codeberg_deploy`, update both places, then delete the old key on Codeberg.

## Making Codeberg the main repository

1. Check that both sites show the same latest commit, then disable the workflow: GitHub > Actions > "Mirror to Codeberg" >
   "..." > Disable workflow.
2. On Codeberg, add a push mirror to GitHub (Settings > Repository > Mirror settings) with a GitHub fine-grained token that
   has "Contents" and "Workflows" write access to this repository. It **overwrites** GitHub, so change code only on Codeberg
   from then on.
3. In each local copy: `git remote set-url origin https://codeberg.org/Mute/Corpus-Mute.git`
4. Delete `mirror-codeberg.yml` and the deploy key, and update this page.

Keep the GitHub repository: GitHub Pages publishes the book and the Linked Art records, and the permanent record addresses
(`https://w3id.org/corpus-mute/linked-art/`) redirect there. To host the records elsewhere, change that redirect first; see
[exhibition-linked-data.md](exhibition-linked-data.md#linked-art-on-github-pages).

# A beginner guide to collaborating on OpenMic with GitHub

**Project:** [wpautz/OpenMic](https://github.com/wpautz/OpenMic)

You already have a GitHub account and access to the project. This guide takes you through your first contribution, from getting a copy of OpenMic to having a teammate review your work. You can practice by changing a short document; you do not need to run the application or have a GPU.

The everyday workflow is: **get the latest main → create a branch → edit → commit → push → open a pull request → review → merge → update your copy.**

## 1. Understand the basic words

- **Git** tracks the history of files on your computer.
- **GitHub** hosts the shared project online and provides reviews and discussions.
- **Repository or repo** means the project files and their recorded history.
- **Clone** means making your own working copy of the repository on your computer. Do this once, then update that copy.
- **Branch** is a named line of work. `main` is the team's shared baseline; your task branch holds your proposed changes. Switching branches changes the files in your working folder.
- **Commit** records a chosen set of changes with a short message. A commit starts on your computer.
- **Push** sends your committed work to GitHub. Saving a file and making a commit do not, by themselves, upload it.
- **Fetch** checks for new remote commits. **Pull** brings remote changes into the branch you have selected.
- **Pull request or PR** asks the team to review changes from your branch before combining them into another branch.
- **Merge** combines changes into the destination branch. Pushing your branch and opening a PR do not merge it into `main`.
- **Conflict** means Git needs a person to decide how overlapping changes should fit together.

A branch is not a separate folder or automatic backup. Push your commits so that your team can access them.

## 2. Agree on a simple team workflow

Use these practices for the exercises and as a starting point for team collaboration:

1. Each person uses their own clone and their own branch for each task.
2. Start new tasks from an updated `main`.
3. Keep a PR focused on one task. Name branches after the work, such as `docs/alex-first-pr` or `fix/upload-error-message`.
4. Propose changes through a PR instead of pushing directly to `main`.
5. Ask another teammate to review. Let the person designated by the team merge after approval and any required checks pass.
6. Agree who owns a task before two people start changing the same area.

These are suggested working practices, **not a claim that GitHub currently enforces them**. A repository administrator can configure required reviews and branch protection separately.

Do not edit the shared running checkout on Crusader1 for this exercise. Use your own computer or your own separate clone. Git branches in a shared folder affect everyone using that folder.

## 3. Choose how to work

**Windows or macOS:** the walkthrough below uses [GitHub Desktop](https://desktop.github.com/), a graphical application that avoids most terminal commands. Install a text editor too, such as the editor you already use.

**Linux or terminal users:** use section 12 instead of the Desktop setup and editing steps. Both methods lead to the same GitHub review and merge steps.

GitHub Desktop officially supports Windows and macOS; see [supported operating systems](https://docs.github.com/en/desktop/overview/supported-operating-systems-for-github-desktop). Neither method requires buying GitHub features or creating a new account.

## 4. Set up GitHub Desktop once

1. Download GitHub Desktop from the official link above and install it.
2. Open it and choose **Sign in to GitHub.com**. Complete sign-in in your browser with the account invited to OpenMic.
3. Complete the Git identity setup. Use your own name and an email associated with your GitHub account. You can find your GitHub-provided private email under your account's **Settings → Emails**.
4. If you need to change that identity later, open Desktop **Settings** on macOS or **Options** on Windows, then the **Git** section.
5. Confirm you can open [OpenMic on GitHub](https://github.com/wpautz/OpenMic) in your browser while signed in.

Your Git name/email identify your commits; they are not your login credentials. For setup details, see [GitHub's Desktop getting started guide](https://docs.github.com/en/desktop/overview/getting-started-with-github-desktop).

## 5. Clone OpenMic once

1. In GitHub Desktop, choose **File → Clone Repository**.
2. Choose the **URL** tab.
3. Enter `https://github.com/wpautz/OpenMic.git`.
4. Choose a local path on your own computer, such as a new `OpenMic` folder under your development projects. Avoid putting a clone inside another repository or a cloud-synchronized working folder.
5. Click **Clone**.
6. Confirm **Current Repository** is `OpenMic` and **Current Branch** is `main`.
7. Open the local folder in your editor and read `README.md`.

You do not need to create a new GitHub repository or click **Fork**: you already collaborate on the shared repository. A ZIP download is not a working Git clone. GitHub documents these controls in [cloning with Desktop](https://docs.github.com/en/desktop/adding-and-cloning-repositories/cloning-and-forking-repositories-from-github-desktop).

Cloning brings down source code, not the ignored model weights, private audio, database or Python environment. Running the application is a separate setup task described in the README. Do not install or restart anything on the shared server as part of learning GitHub.

## 6. Make your first contribution in Desktop

Use a small practice document so that your first PR does not change application behavior. In the examples, replace **alex** with your own GitHub username, using the same replacement everywhere.

### Get current and create your branch

1. In Desktop, select **Current Branch → main**.
2. Check the **Changes** tab. If it contains work you need to keep, finish committing it on its task branch before continuing. Do not discard it to clear the screen.
3. Click **Fetch origin**. If **Pull origin** appears afterward, click it and wait for completion.
4. Select **Current Branch → New Branch**.
5. Name the branch `docs/alex-first-pr` and base it on `main`.
6. Click **Create Branch**. Confirm the branch name at the top has changed before editing.

These are the branch creation controls described in [managing branches in Desktop](https://docs.github.com/en/desktop/making-changes-in-a-branch/managing-branches-in-github-desktop).

### Edit and commit

1. In your editor, open the cloned OpenMic folder.
2. Inside `docs`, create a folder named `practice` if it does not exist.
3. Create `docs/practice/alex.md`. Add a heading with your name and two sentences explaining which part of OpenMic you plan to help with. Do not include private contact details or credentials.
4. Save the file. Return to Desktop and select **Changes**.
5. Click the changed file and inspect the difference. Added lines usually appear green; removed lines usually appear red. Confirm only your intended file is selected for this commit.
6. In **Summary**, enter `Add Alex collaboration practice note`.
7. Click **Commit to docs/alex-first-pr**. If your Desktop version first asks you to preview the commit, review it and confirm.

A file checkbox chooses what the next commit includes. Unchecking it does **not** delete or upload the file. See [reviewing and committing changes in Desktop](https://docs.github.com/en/desktop/making-changes-in-a-branch/committing-and-reviewing-changes-to-your-project-in-github-desktop).

### Publish your work

Click **Publish branch** the first time you upload this branch. Keep it in the existing `wpautz/OpenMic` repository. Later commits on the same branch use **Push origin**.

Check the repository in your browser: its branch selector should now include your branch. If it does not, check whether your commit was pushed successfully and whether you published to the right repository.

## 7. Open a pull request in your browser

These steps work for both Desktop and terminal users:

1. Open [OpenMic pull requests](https://github.com/wpautz/OpenMic/pulls).
2. Click **New pull request**.
3. Set **base** to `main` and **compare** to `docs/alex-first-pr`. Read this as “put the changes from my branch into main.”
4. Check the changed files below the selectors. Your first practice PR should contain only your practice document.
5. Click **Create pull request**.
6. Give it a clear title, such as `Add Alex collaboration practice note`.
7. In the description, explain what changed and how you checked it. You can use:

   ```text
   What changed: Added my practice note in docs/practice/alex.md.
   Why: Practicing the team's branch and review workflow.
   Checked: Read the rendered Markdown and confirmed only this document changed.
   ```

8. Click **Create pull request** to submit it. Use a draft if you are still working and do not want it merged yet.
9. Select a teammate under **Reviewers**, if available, and send them the PR link. If you cannot select reviewers, ask for a review in a PR comment using `@their-username`.

Desktop also offers **Preview Pull Request** and **Create Pull Request** after publishing. GitHub explains that route in [creating a PR from Desktop](https://docs.github.com/en/desktop/working-with-your-remote-repository-on-github-or-github-enterprise/creating-an-issue-or-pull-request-from-github-desktop).

If a PR shows many unrelated files, stop and check the base/compare branches before submitting. Ask a teammate for help if you cannot explain the changes.

## 8. Review a teammate and respond to feedback

### As the reviewer

1. Open the PR and read its description.
2. Open **Files changed**. Read each change and check it matches the stated task.
3. To ask about a line, hover beside its line number, click the **+**, write your comment and choose **Start a review** when offered. Additional comments can join that review.
4. Click **Review changes**. Choose **Comment** for feedback, **Approve** when you think it is ready, or **Request changes** when something should be fixed before merging.
5. Write a short explanation and click **Submit review**. Comments left in a pending review are not sent until you submit it.

For code changes, also check the testing evidence. Do not approve unfamiliar code just to clear a notification. See [GitHub's PR review instructions](https://docs.github.com/en/pull-requests/how-tos/review-pull-requests/reviewing-proposed-changes-in-a-pull-request).

### As the author

Stay on the **same task branch**. Edit the files, save, commit and push again. The existing PR updates automatically; do not open another PR for each correction. Reply to feedback explaining what changed and request another look. Approval and merging are separate actions.

For this practice task, reviewing the document is enough. For application changes, follow the README's relevant tests and report what you actually ran; do not copy old passing results into your PR.

## 9. Merge and get everyone current

The person the team designated to merge should:

1. Confirm the PR targets `main`, is ready for review rather than a draft, and has the agreed approval.
2. Check for unresolved conflicts or required checks. Fix problems rather than bypassing them. A missing automated check does not mean the code was tested.
3. Use the available merge button. **Merge pull request → Confirm merge** is one common method. If the team chooses **Squash and merge**, select that method and confirm instead.
4. Confirm GitHub labels the PR **Merged**. **Closed** alone can mean it was closed without merging.
5. Delete the remote task branch with **Delete branch** when offered, provided nobody still needs it.

The merge methods and available buttons depend on repository settings; see [merging a pull request](https://docs.github.com/en/pull-requests/how-tos/merge-and-close-pull-requests/merging-a-pull-request). This guide does not change those settings.

Afterward, everyone should select `main` in Desktop, click **Fetch origin**, then **Pull origin** if offered. Open the local practice document to confirm it arrived. Create a **new branch** for the next task; do not reuse the merged branch. You can leave old local branches alone until you are comfortable deleting them.

A GitHub merge updates the repository. It does **not** automatically restart or deploy OpenMic on Crusader1, and it does not update other people's working folders.

## 10. Work together without getting in each other's way

Before starting a real task, check the repository's **Issues** and **Pull requests**. If Issues are enabled, use **Issues → New issue** to describe a bug or task, then agree who will handle it. Include reproduction steps, expected behavior and actual behavior for bugs. Use the issue number in your PR description; `Closes #12` is appropriate only if your PR really finishes issue 12. See [creating issues](https://docs.github.com/en/issues/tracking-your-work-with-issues/using-issues/creating-an-issue).

For a task that lasts more than a day, commit your work before updating it with new `main` changes. In Desktop, update `main`, switch back to your task branch, then select **Current Branch → Choose a branch to merge into your branch**, choose `main`, and confirm the merge direction. Push afterward. Updating `main` alone does not update an existing task branch. These controls are covered by [syncing branches in Desktop](https://docs.github.com/en/desktop/working-with-your-remote-repository-on-github-or-github-enterprise/syncing-your-branch-in-github-desktop).

If Git reports a conflict, pause and tell the teammate whose changes overlap yours. A conflict is not lost work. Read both versions together and keep the intended combined result; do not blindly choose “ours,” “theirs,” or “accept all.” Ask an experienced teammate to help with your first conflict.

## 11. Know what belongs in the OpenMic repository

Commit source code, tests, documentation and intended dependency-file changes. Keep these local:

- `.env` and credentials, API tokens, private keys or passwords.
- `.venv/` and downloaded model weights under `models/`.
- Private audio under `test/`, generated results under `output/`, and application data under `data/`.
- Local databases, logs and caches.

`.env.example` is an intentionally shareable configuration template. Use placeholders in it, never working secrets. Our `.gitignore` also excludes audio files while allowing deliberately prepared synthetic fixtures under `tests/fixtures/`.

Always inspect the changed-file list before committing. Ignore rules do not remove files already committed to history. If a secret is committed or pushed, notify Will immediately so it can be revoked or rotated and the history handled correctly; deleting the visible file alone is insufficient. Do not use a force-add option to get around ignore rules without understanding why the file was excluded.

Read the [application README](../README.md) for setup and testing, and [Jose's frontend integration guide](frontend-integration.md) for the API. Coordinate AI package or model changes before making them; this project preserves a working inference configuration. Jose's separate React frontend is a separate project, not a folder to invent in this backend repo.

## 12. Optional terminal workflow

Use this section **instead of** the Desktop setup and branch/commit steps. The browser review steps in sections 7–9 stay the same. Run one command at a time and stop if it reports an error. Do not copy a terminal prompt such as `$` or `will@crusader1:`.

### Install tools and sign in once

Install [Git](https://git-scm.com/downloads) and [GitHub CLI](https://cli.github.com/) for your own operating system. Open Terminal on Linux/macOS or Git Bash on Windows. Check:

```bash
git --version
gh --version
gh auth login
```

For `gh auth login`, choose **GitHub.com**, **HTTPS**, **Yes** when asked to authenticate Git, and browser sign-in. Finish the browser instructions. Check the signed-in account with `gh auth status`. This method avoids putting access tokens into commands; see [GitHub's HTTPS authentication instructions](https://docs.github.com/en/get-started/git-basics/caching-your-github-credentials-in-git).

From a folder where you keep your projects, clone once:

```bash
git clone https://github.com/wpautz/OpenMic.git
cd OpenMic
```

If you already cloned it, open a terminal in that existing folder instead; do not clone inside it. See [Git clone](https://git-scm.com/docs/git-clone).

Set your commit identity for this repository. Replace the sample values with your own name and GitHub-associated email or GitHub private email:

```bash
git config user.name "Your Name"
git config user.email "your-github-email@example.com"
```

These commands apply to this clone, not everyone else's configuration. See [Git configuration](https://git-scm.com/docs/git-config).

### Start a new task

Replace **alex** below with your GitHub username. First confirm you have no unfinished local changes:

```bash
git status
```

Continue only when it says `working tree clean`. Then:

```bash
git switch main
git pull --ff-only origin main
git switch -c docs/alex-first-pr
```

`switch main` chooses the baseline, `pull` updates it, and `switch -c` creates and selects your new branch. `--ff-only` stops rather than automatically combining divergent history; if it fails, ask for help. See [Git switch](https://git-scm.com/docs/git-switch) and [Git pull](https://git-scm.com/docs/git-pull).

Use your editor to create `docs/practice/alex.md` with the short practice note from section 6. Save it, then:

```bash
git status
git add docs/practice/alex.md
git diff --cached
git commit -m "Add Alex collaboration practice note"
git push -u origin docs/alex-first-pr
```

`add` selects the file for the next commit; `diff --cached` shows the selected content. New files may not appear in a plain `git diff` until you stage them. If a long diff opens in a pager, press `q` to return to the prompt. The commit records that selection; the push publishes your branch and sets its upstream so future `git push` commands know where to send it. See [Git add](https://git-scm.com/docs/git-add) and [Git commit](https://git-scm.com/docs/git-commit).

Now follow section 7 to open the PR in your browser. To address feedback, edit and save, then repeat the `add`, review, `commit`, and `push` steps on this same branch; choose a new message describing the correction. You do not need `-u` on subsequent pushes.

### Update an existing task branch

Commit your own edits first. While on your task branch:

```bash
git fetch origin
git merge --no-edit origin/main
```

If the merge succeeds, run the relevant checks and `git push`. If it reports conflicts, do not push: ask for help. With a clean working tree before the merge, `git merge --abort` cancels that unfinished merge and returns you to its starting point. See [Git merge](https://git-scm.com/docs/git-merge).

After your PR is merged, get current before the next task:

```bash
git switch main
git pull --ff-only origin main
```

Leave the old local branch in place if you are unsure about deleting it. Start the next task with a new branch from this updated `main`.

## 13. Fix common beginner problems safely

**You changed a file on main but have not committed.** Create a new task branch before committing. In Desktop, if prompted, choose to bring your changes to the new branch. In a terminal, use `git switch -c docs/alex-correction` with a unique branch name. Then inspect and commit there.

**You already committed on main.** Do not push it to `main` or run a destructive reset. Keep the folder intact and ask a teammate to help move the commit onto a task branch and restore local `main` safely.

**Your file is saved but teammates cannot see it.** Check the branch, commit the intended file, then publish/push that branch. They must view that branch or PR, not `main`, before it is merged.

**Push is rejected with a non-fast-forward error.** Do not force-push. With your work committed on its task branch, fetch and merge the corresponding remote task branch, resolve any conflicts with help, then push again. For example, while on `docs/alex-first-pr`: `git fetch origin`, then `git merge --no-edit origin/docs/alex-first-pr`, then `git push` after successful checks. This is different from incorporating `main`. See [GitHub's rejected-push guidance](https://docs.github.com/en/get-started/using-git/dealing-with-non-fast-forward-errors).

**You staged a file by mistake.** In Desktop, uncheck it before committing. In a terminal, `git restore --staged docs/practice/alex.md` removes it from the next commit while keeping the file's contents. Replace that path with the intended file. See [Git restore](https://git-scm.com/docs/git-restore).

**GitHub says repository not found or permission denied.** Open the project URL in your browser, confirm the account, and check your Desktop or CLI sign-in uses that same account. If access still fails, ask Will to check your collaborator permissions. Do not create another repository as a workaround.

**You see unexpected deletions, hundreds of changes or a conflict you do not understand.** Stop and share the branch name, error message and intended task with the team. Do not select “Discard all changes,” delete the clone, force-push or run `git reset --hard` to make the warning disappear.

## 14. Your daily checklist

Before editing: update `main`, create a task branch and confirm its name.

Before uploading: inspect the diff, exclude private files, run the relevant checks, commit and push.

Before merging: open a PR, explain the change, obtain review and satisfy the team's checks.

After merging: update your local `main` and use a new branch for the next task.

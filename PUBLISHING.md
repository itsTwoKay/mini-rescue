# Publishing this to GitHub

You need to do this once. It takes about three minutes, and afterwards
`MiniRescue.exe` builds itself automatically and lives on a public download page
that anyone can use.

## What you need

**Git for Windows**, if you don't already have it:
<https://git-scm.com/download/win> — run the installer and accept every default.

## Step 1 — Create the empty repository

1. Go to <https://github.com/new>
2. Repository name: **`mini-rescue`**
3. Select **Public**
4. Leave **"Add a README file" unticked** — this matters; the upload fails if
   the repository already has files in it
5. Click **Create repository**

Leave the page it shows you alone. You don't need anything from it.

## Step 2 — Run `publish.bat`

Double-click **`publish.bat`** in this folder.

It will ask for your GitHub username, then upload everything. A browser window
will open once asking you to sign in to GitHub — approve it, and it won't ask
again. No access token is involved.

## Step 3 — Wait for the build

The upload finishes by tagging version 1.0.0, which starts the build
automatically. Watch it at:

```
https://github.com/YOUR-USERNAME/mini-rescue/actions
```

It takes roughly five minutes and runs three jobs: the test suite, then the
Windows and macOS builds. When it's finished, the applications appear at:

```
https://github.com/YOUR-USERNAME/mini-rescue/releases
```

That releases page is the link to share with anyone who needs the tool. They
download `MiniRescue.exe` and run it — no Python, no folders, no instructions
beyond the four steps in the app itself.

## Afterwards

Two small things worth doing:

**Update the README links.** Two files contain the placeholder `OWNER` in a
GitHub URL: `README.md` (in the "Running from source" section) and
`.github/ISSUE_TEMPLATE/config.yml`. Replace `OWNER` with your username. You can
edit both directly on the GitHub website — click the file, then the pencil icon.

**Revoke the access token you generated.** Go to
<https://github.com/settings/tokens> and delete it. It was never used, but any
token that has been typed into a chat window should be treated as compromised.

## Releasing an update later

If you change anything, from this folder:

```
git add -A
git commit -m "Describe what changed"
git push
git tag v1.0.1
git push origin v1.0.1
```

The new tag triggers a fresh build and a new release. Version numbers must not
repeat.

## If something goes wrong

The most common failure is the repository not being empty — that happens if
"Add a README file" was ticked in step 1. Delete the repository
(Settings → scroll to the bottom → Delete this repository) and create it again
without the README.

Nothing `publish.bat` does can harm the files on your computer. If it fails, fix
the cause and run it again.

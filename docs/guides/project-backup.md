# Backing up a project before a new kit version

Before a new version of the kit runs on a report project, keep a copy of the project as it is.

## Where to run it

Do every project run, the backup included, from **a chat opened in the project's own folder**: open the Claude
desktop app (or VS Code) on the project folder itself, not on the master kit or another project. The kit's safety
checks treat the folder the chat was opened in as the project: from any other folder, the project's own files count
as "outside the project" and changes to them are refused.

## What to say

"Back up my project". The assistant runs `pbik project backup` for you.

## What it does

- It copies the whole project folder (the report, the model files, the design folder, its history) into a new folder
  beside it, named `<project>-before-<version>`, where the version is the kit's version that is about to run.
- It only copies: nothing in the project is moved, changed or deleted.
- It never writes over an earlier backup: a second backup for the same version gets `-2`, then `-3`.
- The Model folder is copied as it is, without being opened or read. If the project holds restricted data, the copy
  holds it too: keep the backup on the same laptop, and delete it yourself when you no longer need it.

To go back, close Power BI Desktop and open the backup folder's report instead (or ask the assistant to compare the
two folders).

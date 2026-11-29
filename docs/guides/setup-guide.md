# Setup guide

For anyone setting up the Power BI report kit on their own laptop. No terminal and no kit knowledge needed: you
install a few things, then ask the assistant to do the rest. About 30 minutes, most of it waiting.

<!-- slot: setup-intro -->

## Part 1: before you start

### 1. Software (ask IT for anything you can't install yourself)

| You need | Why | Where it comes from |
| --- | --- | --- |
| Power BI Desktop (from the Microsoft Store if you can) | builds and shows the reports | Microsoft Store, or your company portal |
| VS Code with GitHub Copilot, or the Claude desktop app | where you talk to the assistant | your company portal, or code.visualstudio.com |
| Python 3.10 or newer | runs the kit's tools | Microsoft Store, or your company portal |
| Git for Windows | saves a version of your report after every step | git-scm.com, or your company portal |

Nothing else needs administrator rights: the kit installs the rest for your user only.

<!-- slot: it-ticket -->

If something is blocked, don't look for a way round it. "Set me up" (Part 2) writes the request text for IT for you.

### 2. Power BI Desktop settings

In Power BI Desktop: **File > Options and settings > Options > Preview features**. Make sure these are ticked
(newer Desktop versions have some of them on already), then restart Desktop:

- Power BI Project (.pbip) save option
- Store reports using enhanced metadata format (PBIR)
- the Desktop Bridge, if your Desktop lists it (it lets the assistant reload the report for you; without it you
  get short click steps instead)

<!-- slot: setup-screenshots -->

### 3. Get the kit, outside OneDrive

Get a copy of the kit from the person who looks after it (a download or a clone) and put it in a folder **outside
OneDrive**, for example `C:\Users\<you>\pbip-kit`. OneDrive can lock files while Desktop saves them, which breaks
reports. Open that folder in VS Code (File > Open Folder) or in the Claude desktop app.

## Part 2: "set me up"

In the chat, type: **set me up**

The assistant runs one check of everything and installs what it may: Python packages for your user, the kit's
visual tools (about 10 minutes the first time), this laptop's settings. It then builds a tiny made-up test report,
opens it in Desktop if the Bridge is on, and deletes it again. You get a checklist:

- **green**: ready;
- **yellow**: works, with one plain next step;
- **red**: needs something you or IT must do; the next step says what, and the request text for IT is ready.

It asks you **one** question: where to save your reports. Pick a folder outside OneDrive (the suggestion is fine).

Run it again whenever you like ("check my setup" looks without changing anything, "fix my setup" fixes what it
can). A saved setup report is kept for support.

<!-- slot: setup-after -->

## If something goes wrong

- Say **fix my setup**. The assistant fixes what it can and checks again; something only counts as fixed when its
  check is green.
- After two tries it stops and writes a problem report: say **report a problem** and send the file it names to the
  person who looks after the kit. It holds no data, no names and no folder paths.
- Some things can't be fixed from your laptop (an IT block, missing access, a tenant setting, a licence). The
  assistant says so and gives you the message to send.

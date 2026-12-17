# Build guide

How to build a report with the kit, from an empty folder to a published report. You talk to the assistant in plain
words; it does the work and tells you what happens next. Do the setup guide first.

<!-- slot: build-intro -->

## 1. Create a project

Say: **new project Sales review** (any name). The project gets its own folder in your reports folder with a
**Reference** folder and a **Model** folder. It keeps its own history: a version is saved after every build and
every approval.

## 2. Add your model or data (one of these)

| You have | Put it here | What the kit does |
| --- | --- | --- |
| Your own Power BI project with its data loaded (saved as a .pbip) | the project folder itself | builds on your real fields, with no approval windows; public and internal data may be screenshotted and checked, any other class is in **privacy mode**: no screenshots, no data values, no queries |
| A published model (its saved project, or its model definition) | the **Model** folder | makes a made-up copy of the model to build on, then connects to the real one at the end |
| Only requirements, pictures or a wireframe | the **Reference** folder, or just say what the report is for in the chat | makes a made-up model from your requirements (no approval window); real data comes later |
| An existing report to improve (its report folder) | the **Reference** folder | reads it, scores it, then you choose "polish" (keeps its layout, titles and comparisons) or "redesign" |

If the data is restricted, the kit designs on a made-up copy only; when the report is done, you can connect it to
the real published model yourself, in the matching and go-live windows. While it is connected, the kit runs no
queries, checks or screenshots until you switch it back to the made-up copy. If nobody has said how sensitive the
data is, the kit asks first and does nothing else until you say.

<!-- slot: model-notes -->

## 3. Add references

Pictures, screenshots of other reports, a wireframe, or a short requirements note go in the **Reference** folder.
Never put data there (spreadsheets, CSV files, exports): the kit refuses them and says which file to move out.

## 4. Start

Say: **start**. The assistant reads everything first and tells you the route in one line. It asks at most two
questions in the whole build (each with a suggested answer); with an empty project it may ask what the report is for.
Saying **use your best judgement** takes the suggested answers.

## 5. Check the Key choices

The plan comes as a picture of each page, with a **Key choices** box at the top: at most three things that matter
most, the main number's definition first, and what else was possible ("also available: ..."). Say **change ...** to
change any of them, or **OK** to build.

## 6. Approvals

Some steps only you may approve. A window opens in front of your other windows: it says what happens, what's safe,
and what to check. Click **Yes** or **No**; No changes nothing. You don't type your name: the kit records your
Windows sign-in. The assistant carries on by itself after you answer.

## 7. Review

After the build, open the report in Power BI Desktop and look. The assistant gives it a polish score and fixes what
it finds. Say **check my report** any time for a health check.

### While the assistant works

Before the assistant changes the report's files, and before it closes or reloads a Power BI Desktop window, it asks Desktop
whether anything in this report is unsaved. If so, it stops, changes nothing, and says: "Desktop has unsaved changes. Save,
or close without saving, then type continue." It also counts another report that uses the same model. It asks you before it
closes or reopens a report window; if you'd rather do it yourself, save or close Desktop, then type **continue**.

Two things it can't protect you from:

- **The window it opens itself.** To take its pictures the assistant opens the report and works in it, and Desktop doesn't
  say whose unsaved change is whose. An edit you make there can look like its own work and be lost. Leave that window alone
  until the summary appears. It tells you so before the window opens, and again in the summary.
- **The very moment it writes or closes.** It looks again before every file and right before it closes a window. An edit made
  in the split second after that last look is too late to be seen. For files it looks once more afterwards and puts them back
  as they were; an edit in a window that is closed at that moment is lost. Don't edit this report while it says it's building.

A change you make by hand doesn't last even when you save it: the next build puts back whatever the plan sets. Say the
change in the chat instead.

<!-- slot: build-screenshots -->

## 8. Go live

When the report looks right on made-up data, the assistant connects it to the real model (an approval window). It
then asks for **one number you already know** from the real data (or say skip). It compares it on your laptop and
only says "matches" or "about X% off"; the real value appears only in a window on your screen.

<!-- slot: screenshot-policy -->

## 9. Publish

Publish from Power BI Desktop as usual (Home > Publish), to the workspace your team uses.

## If something goes wrong

| Say | What happens |
| --- | --- |
| something's wrong | the assistant works out whether it's your setup, the report or the last error, and runs the right fix |
| what went wrong? | the last thing that failed, in plain words |
| continue my report | picks up exactly where the last chat stopped |
| check my report | a health check: slicers, empty visuals, model changes, export rules, Desktop version, theme |
| show my versions | the saved versions, with times |
| go back to 14:05 | the report as it was then (close Desktop first) |
| undo the last build | the report as it was before the last build |
| fix my setup | setup checked and fixed again |
| refresh project | an older project uses the kit you have installed, with its newest safety checks (nothing is deleted) |
| report a problem | one file for support, with no data, names or folder paths |

A fix only counts when its check is green again. After two tries the assistant stops and gives you a problem report
to send; it never keeps guessing.

# The example layer

A made-up company layer for a company that doesn't exist (Example Co.). It shows every plug-in point a company
layer can use, so a real layer has something to copy the shape of. Nothing in it is real, and it is never active
unless someone makes it so (`pbik layer use example`; `pbik layer use none` turns it off again).

The rule for what goes where: **would this be useful at any company?** Yes: it belongs in the core (write it on
the layer's bring-home list). No: it belongs in the layer. The whole story is in
docs/architecture/core-and-layers.md.

| Plug-in point | Here | What it does while the layer is active |
| --- | --- | --- |
| Project defaults | layer.json `projectDefaults` | honestData (privacy mode `suppress`) and routes (HTML, Deneb, kit visuals on) for every project that doesn't set them itself |
| Approval window | layer.json `policy.approvalWindow.code: always` | the approval window always asks for the typed code, not only while screen control is on |
| Data classification and screenshots | `policy.dataClassification` | new projects default to internal; internal and restricted reports take screenshots and run DAX on the made-up model only |
| Restricted-data list | `policy.restrictedData` | a model with a column named like `*Salary*` is guarded as restricted, whatever its class |
| Harness browser | `policy.harnessBrowser` | Playwright's own Chromium (a machine's kit.local.json `harnessBrowser` still wins) |
| Org chart layout | `policy.orgChartLayout: d3tree` | org-chart kit visuals get the Standard layout (d3.tree) unless layout.json sets one |
| Lessons | lessons/example.md (EX-01) | read after the core lessons; checked by tools/lessons.py |
| Rules | rules/example-rules.md | added to Claude Code (.claude/rules/layer/) and Copilot (.github/instructions/) by `pbik layer sync` |
| Commands | commands/example-hello.md | `/example-hello` in Claude Code, `/layer-example-hello` in Copilot |
| Model packs and notes | packs/Example Orders/ | listed as a team pack folder; model-notes.md beside the pack |
| Docs | docs/ (setup guide, IT requests, screenshots) | listed by `pbik layer show` and in the generated rules |
| Themes | themes/presets/example-brand.json | `/theme` and gen_tokens.py offer the preset `example-brand` |
| Templates | templates/cardVisual.example-card.json | `pbik build` finds the template; a layer template named like a core one wins |
| Wireframe extras | wireframe/extra.css, extra.html | drawn into every high-fidelity wireframe (here: a "made-up layer" footer) |
| Guide slots | docs/slots/ (it-ticket, setup-screenshots, build-screenshots, screenshot-policy, model-notes) and made-up pictures in docs/screenshots/ | filled into the setup and build guides; the IT request text setup writes |
| Real-data screenshots | `policy.dataClassification.realDataScreenshots: ["public"]` | screenshots of real data only for public reports |
| Layer tests | tests/test_example_layer.py | run by tools/run_tests.py only while this layer is active |
| Bring-home list | bring-home.md | general improvements to take back to the core; doctor counts the open ones |

# Setup guide (example layer, made up)

The company's own setup steps, on top of the core's docs/WORK-SETUP.md. A real layer replaces this text with its
company's steps; this one is made up.

1. Copy the company kit (the core plus this layer) to a folder of your own and open it in Claude Code or VS Code.
2. Make the layer active on this machine: the agent runs `pbik layer use example`.
3. Set this machine's Power BI Desktop version: the agent runs `pbik machine set targetDesktop <version>`.
4. Run `tools/doctor.ps1`; send the FAIL lines with docs/it-requests.md (this layer's version of the IT request).

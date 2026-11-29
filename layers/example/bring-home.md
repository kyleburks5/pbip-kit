# Bring-home list: the example layer

General improvements found while working in this layer: things that would help at any company, so they belong in
the core, not here. Write each one as a **description** of the change (what, why, how you'd know it works), never
as a copied file or a patch: the core is changed only where it is made, and a copied file would bring company
content with it.

- One item per line, `- [ ]` while open, `- [x]` once the core has it (note the core version).
- Say what went wrong or what was missing, the general fix, and the check that shows it works.
- No company names, people, data, paths or screenshots.
- `tools/doctor.ps1` and `pbik layer show` count the open items; take them home at the next core merge.

## Items

- [ ] Made-up example: the approval window could show the gate's name in its title bar, so a person with two
  windows open knows which is which. Check: open two gates; each title names its own step.
- [x] Made-up example, already in the core (v1.12.6): layer tests run only while their layer is active.

# Private: used with the author's permission; never public

Everything in this folder (design/udf/library/, today the `park-kpi` library and its index) is used with the
author's permission (design/udf/udf-kpi-library-provenance.md). It is part of the core, so every core release and
every company kit made from it carries it, but it is **private**:

- never copied into anything public: the examples repository, a public fork, a blog post, a shared screenshot of
  its code;
- `python tools/export_check.py --public` (and `--root <repo>`, which checks another repository as public) fails on
  any file from this folder, any copy of one of its files, and any of its function names (`Park.SVG.*`,
  `Park.Icons.*`); no allow-list entry lets them through;
- a core release that holds it says so (`pbik core release`), and core-manifest.json lists the folder under
  `private`.

The folder stays where it is (the kit's code reads it here), so nothing about how the library is used changes.

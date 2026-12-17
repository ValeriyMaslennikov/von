# GDScript viewer agent guide

This file applies to `client_godot/`. Read it **before** touching any `.gd` file.

## Hard rules (break any → the viewer silently falls back to the old build)

1. **Spaces, 8 per level. Never introduce a tab.**
   Every `.gd` file in this directory is indented with **spaces** (verified:
   `main.gd` = 6177 space-indented lines, `verify.gd` = 766 — counts updated
   2026-12-17; recheck with the command below before trusting the number —
   and **zero** tab
   characters in any `.gd` file). Indentation depth must be a multiple of 8.
   A single tab-indented line inside a space-indented file is a **parse error**
   that kills the entire file, and the viewer then keeps running the previous
   build — so it looks fine while your change never ran.

   ```bash
   grep -cP '\t' *.gd          # must be 0 for every file
   grep -oP '^ +' main.gd | awk '{print length}' | sort -n | uniq -c
   # every count must be a multiple of 8
   ```

2. **`_mk_label(parent, …)` already calls `parent.add_child(l)`.** Never wrap it:

   ```gdscript
   # WRONG — runtime "already has a parent" crash
   fv.add_child(_mk_label(fv, "text"))

   # CORRECT
   _mk_label(fv, "text")
   ```

   (GDScript comments are `#`. `//` is not a comment here — it is a syntax error.)

3. **One parse error = the whole script is dead.** Godot logs it once and
   continues with the cached build. After **any** change to a `.gd` file, run
   the harness:

   ```bash
   # Gateway must be running: start_von.bat  (or: python -m vnp_sim gateway …)
   "C:/Users/User/Tools/godot/editor/Godot_v4.7.2-stable_win64.exe" \
     --headless --path client_godot res://verify.tscn --quit-after 8000
   ```

   You must see `RESULTS: N passed, 0 failed`, with no `Parse Error` and no
   `SCRIPT ERROR` lines. If either appears, your change is broken — do not
   commit it and do not claim the visual bug is fixed.

4. **Unique variable names within one function.** `_build_hud()` is ~180 lines
   with many local `VBoxContainer`s. Declaring `fv` twice in the same scope is
   a parse error (`There is already a variable named "fv" declared in this
   scope`). Name them by role: `fv`, `fleet_v`, `info_v`, …

5. **Statements must stay inside their function body.** A merge can push a line
   to column 0, turning it into a class-level statement — parse error
   (`Unexpected identifier "overlay" in class body`). After resolving any
   conflict, re-check that the line's indent is still a multiple of 8.

## Verification checklist

Before saying "visual bug fixed":

- [ ] `grep -cP '\t' main.gd` → **0** (no tabs)
- [ ] every leading-space count is a multiple of 8
- [ ] `grep -c "add_child(_mk_label(" main.gd` → **0**
- [ ] `grep -c "var fv := VBoxContainer" main.gd` → **1**
- [ ] headless verify prints `0 failed`
- [ ] no `Parse Error` / `SCRIPT ERROR` / `^ERROR` in the Godot output

## Python side (when the same agent edits `vnp_sim/`)

- `pytest tests/ -q` — 0 failures.
- `ruff check .` — clean.
- Integration tests need the gateway up:
  `python -m vnp_sim gateway --seed 42 --tps 20 --bots 3`.

## Common merge-conflict traps

When resolving a rebase/cherry-pick conflict in `main.gd`:

1. A conflict marker can strip one indent level, promoting a function-body line
   to class scope. Recount the leading spaces; the depth must be a multiple of 8.
2. Prefer resolving by hand over `git checkout --ours/--theirs` for whole files:
   the bundle side often carries a *better* version of the same fix, and a blind
   pick silently reverts the other side's work.
3. Re-run the harness. A clean `git status` does **not** mean the script compiles.

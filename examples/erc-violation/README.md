# Example: `erc-violation`

A KiCad 9 **hierarchical** schematic that **deliberately fails ERC**. The root
sheet holds only a sheet symbol; the sub-sheet `sub.kicad_sch` holds resistor
`R1` with both pins unconnected, so ERC reports two `pin_not_connected` errors
on `/sub/`.

It guards two things:

- ERC runs over the whole hierarchy, not just the root sheet;
- a project with no board fails the `fail-on-drc` gate ("no board found: DRC did
  not run") unless that gate is turned off.

## Files

| File | Purpose |
| ---- | ------- |
| `erc-violation.kicad_pro` | KiCad project file |
| `erc-violation.kicad_sch` | Root sheet: one sheet symbol |
| `sub.kicad_sch` | Sub-sheet: `R1` with unconnected pins |
| `kicad-bot.json` | Verify config (`schematic_parity` off: no board) |

## Run it locally

```bash
pip install kicad-bot          # plus KiCad 9 or 10 for kicad-cli
kicad-bot-verify --project-dir examples/erc-violation --no-fail-on-drc
echo "exit code: $?"           # -> 1 (the ERC gate tripped)
```

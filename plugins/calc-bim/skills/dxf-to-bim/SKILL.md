---
name: dxf-to-bim
description: Author BIM (IFC) from measurements taken directly off 2D DXF plans. Use when the user has a DXF/CAD drawing and wants to turn measured geometry (areas, lengths, counts) into an IFC model with quantities and cost-code classification for estimating or visualization. Triggers include "DXF to BIM", "IFC from plans", "model my takeoff", "measure off the drawing into BIM", "turn CAD into IFC".
---

# DXF → BIM (IFC)

Turn measurements taken off a 2D DXF into a valid, georeferenced IFC model whose
elements carry base quantities (`Qto_*`) and cost-code classifications. Built to
feed an estimating workflow, not just a viewer.

The deterministic pipeline is `bimforge.bim` (`est-bim` CLI).

## Prerequisites
Requires ezdxf, shapely, ifcopenshell and numpy — all in the base install;
run `~/.estimating/bin/est-bim --help` to confirm. If that command is not
found, see the **Setup** block above.

## Workflow
1. **Get the DXF.** Confirm the drawing file and its drawing units
   (mm / cm / m / ft / in). If unknown, inspect with ezdxf or ask the user.
   (No drawing yet? `~/.estimating/bin/est-bim sample --dir demo --with-configs` writes a sample
   plan DXF plus matching example maps so the pipeline runs out of the box.)
2. **Build/confirm the layer map.** Start from the shipped
   `layer_map.example.yaml` (written by `~/.estimating/bin/est-bim sample --with-configs`) and
   edit one entry per DXF layer the user wants modeled. Each entry sets:
   - `ifc_class` (e.g. IfcSlab, IfcWall, IfcColumn): the class that says what the
     feature is. `IfcBuildingElementProxy` is the last resort, for a thing no class
     fits; say so to the user.
   - `feature`: `area` (closed polylines / hatches → Area, Perimeter, Volume),
     `linear` (open polylines / lines → Length + ribbon of `width`), or
     `count` (block INSERTs → one element each, Count = 1)
   - `height` (extrusion / thickness), and for linear, `width`
   - `classification` `{system, code, name}` — **this is the cost-code link**;
     make it match the estimate's coding (Caltrans item code, MasterFormat,
     Uniclass, or the org's own codes)
   - optional `properties` (`{set: {property: value}}`): only what has no other
     slot, such as a standard set's `Status` or `Reference`. A quantity, pay code,
     station or strength has its own slot; see
     `../build-structure/references/ifc-data-placement.md`. Never name a custom
     set `Pset_` or `Qto_`, and never put a unit in a property name.
   Set `units.dxf_length_unit` and, if the DXF has real survey coordinates,
   `georeference.crs_epsg` so the model round-trips to KML/GIS. Choosing that
   CRS + vertical datum is trap-prone (ftUS-vs-metre EPSG rescale, NGVD29 vs
   NAVD88) — see the georeferencing reference in build-structure
   (`../build-structure/references/georeferencing.md`).
3. **Run the pipeline:**
   ```bash
   ~/.estimating/bin/est-bim dxf2bim --dxf <plans.dxf> --config <layer_map.yaml> --out model.ifc
   ```
   It reports how many features were extracted per layer and writes `model.ifc`.
4. **Verify before trusting it.** Re-open the IFC and validate it:
   ```bash
   ~/.estimating/bin/est-bim validate model.ifc
   ```
   It prints one line per section (`schema`, `rules`, `alignment`, `structure`,
   `takeoff` — the takeoff contract, `takeoff.ids` — and `coverage`, which is
   advisory), the per-class count table, a `verdict:` line, and a closing
   `not run:` line naming buildingSMART's normative rule set, which it never runs
   locally (that line alone is not a problem).
   - **exit 0, `verdict: clean`** — every section passed; go on.
   - **exit 1, `verdict: issues`** — a section failed: report its line and fix the
     IFC (or the layer map) before proceeding.
   - **exit 1, `verdict: incomplete`** — a section did not run (its line says
     `not run` and why). The file is *not proven*: do not report it as valid.
     `--no-rules` always gives this. If the line says `pip install bimforge[ids]`,
     the environment is missing that extra. Under the plugins, run
     `~/.estimating/bin/ensure-extra ids`; elsewhere, `pip install "bimforge[ids]"`.
     Then validate again.
   - **exit 2, `verdict: unreadable`** — the IFC (or an `--ids` document) could
     not be read.

   `--json PATH` (or `--json -`) writes the `bimforge-validate/1` result for a
   script; `--ids extra.ids` also holds the file to another IDS document.
   Report the per-layer counts and any skipped entities (printed to stderr) to
   the user; never silently drop geometry. Treat each finding as work to do:
   fix the layer map and rebuild.
5. **Hand off.** The IFC is now input to the `bim-to-takeoff` skill (quantities →
   bid items) and/or a viewer (Bonsai, FreeCAD BIM).

## Notes
- Linear runs are drawn as a buffered ribbon for visibility; the stored
  **Length is the exact centerline** (the ribbon is cosmetic).
- Schema defaults to **IFC4X3_ADD2**, the civil schema (alignments, the
  facility tree, earthworks classes). Navisworks, Revit, Solibri, BIMcollab
  and most browser viewers cannot open IFC4X3 at all — they show an empty
  model and raise no error, which nobody can tell from a broken export. When
  the file is going to one of those, set `schema: IFC4` and say so;
  `~/.estimating/bin/est-bim build` prints a note whenever it has to downgrade a 4X3-only
  class (e.g. `IfcEarthworksFill`) to fit IFC4.
- Hatches with island holes: switch to IfcOpenShell's arbitrary-profile-with-voids
  API (extension point noted in `bimforge/bim/dxf2bim.py`).

## Related skills
- `ifc-to-dxf` — the reverse geometry route: flattens any IFC (ours or a
  foreign Tekla/Revit export) back into a plan-view DXF, for models that
  arrive without a DXF origin.

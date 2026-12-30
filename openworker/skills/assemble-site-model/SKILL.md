---
name: assemble-site-model
description: Combine built structure models, LandXML alignments, survey control and plan layout points into one georeferenced IFC4X3 site model, placing structures by station and offset. Use for "site IFC", "federate the models", "put the headwalls on the alignments", "add project control to the model". For one structure use build-structure.
---

# Assemble a site model

> **Setup:** If `import estimating_tools` fails, install the bundled wheels: `pip install "$(ls <resources_path>/../_dist/bimforge-*.whl | tail -1)" "$(ls <resources_path>/../_dist/estimating_tools-*.whl | tail -1)[plugin-core]"` — `<resources_path>` is the path `load_skill` returned for this skill. Then retry. (`openworker/install.py` normally does this at install time, so you should only need the fallback on a fresh or relocated Python env.)

The helper is `scripts/site_model.py` beside this file. Run it with
`python`; `--help` lists the arguments.

1. **Alignments.** `est-bim landxml-alignments` reads the
   designer's LandXML. Then `site_model.py alignments` writes the shared form
   that specs reference.
2. **One frame in every spec.** Give each structure spec the same `project`
   block: `guid_ns`, `epsg` (from the survey notes, not guessed), `base` at a
   published control monument as `[E, N, H]`, vertical datum, `facility`, and
   `alignments:` pointing at the shared file. Remove `ifc_allow_local`.
3. **Placement from plan corners.** Transcribe each wall's two corner callouts
   into a walls file and run `site_model.py place --strict`; paste the printed
   `placement:` block into the spec. `--strict` exits 1 when a wall's corners
   disagree with its length; corners listed right-then-left always stop the run.

   ```yaml
   walls:
   - name: HW-1
     alignment: CULVERT 1
     length_ft: 12.5       # from the wall table
     front_ft: 1.0         # stem front face, local y
     base_ft: 1.0          # top of footing, local z
     elevation: 1456.04    # world elevation of that local z: flow line less the invert height
     end: begin            # begin | end of the culvert
     corners:              # left of the pipe, then right, looking ahead
     - {station: 1049.94, offset: 6.25, side: Lt}
     - {station: 1050.06, offset: 6.25, side: Rt}
   ```
4. **Build** each spec with `est-bim build`, then
   `site_model.py federate SPEC... --out site.ifc --alignments shared.yaml`.
5. **Survey points.** `site_model.py points site.ifc` with `--control` (the
   `point_id,description,northing_ft,easting_ft,elevation_ft` CSV that
   `draw-control-sheet` uses) and `--layout`
   (`alignment,station,offset,side,elevation,elevation_source,sheet,text`).
   Record where each elevation came from; an interpolated or ground elevation
   must not read as a flow line.
6. **Verify** before handing over: `est-bim validate`; compare each wall's
   modelled front corners with the plan callouts; plot one structure with its
   points and look at it.

## What goes wrong on real plan sets

- Callouts carry typos: a wrong station digit, `Lt` for `Rt`, another system's
  number. Test each against the sheet, the pipe length and slope. Correct only
  what that evidence settles, and list every correction for an RFI.
- A culvert LandXML may be stationed from 0+00 while the sheets read 10+xx.
  Compare the first station of each alignment with its callouts.
- Corner callouts that disagree with the standard-plan wall length are a
  finding. Keep the standard length, say which corner misses, and raise it.
- Alignments split at angle points become `name [1/2]`, `[2/2]`; pick the piece
  by station.
- Coordinates are grid values. State the combined factor; do not apply it
  silently.

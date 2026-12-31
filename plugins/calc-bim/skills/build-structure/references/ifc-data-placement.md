# Where each kind of data goes in an IFC

A model built for a bid is read by `est-bim takeoff`, by BidSheet.ai, by a viewer
such as Bonsai or Revit, and by the next estimator's script. Each of them reads a
kind of data from one place. Data written anywhere else is lost to them, and
a script reading it has to guess. This page says where each kind goes. It holds
for every route: a shipped family (`build-structure`), a bespoke model over
`bimforge.author` (`author-structure-model`), a DXF measured into a model
(`dxf-to-bim`), and a model from elsewhere you are bringing up to the contract
(`bim-to-takeoff`).

## The rule

**A number goes in a quantity set or the geometry.** A volume, an area, a length,
a count or a weight is a quantity of the element, written in the class's
standard quantity set (`Qto_<Class>BaseQuantities`) in the file's units. Where
no quantity fits, the number is the shape of the solid. A property that holds a
quantity means the model is missing something: an element, a material, or a
quantity on the element that should carry it. Model what is missing.

Three corollaries:
- **No unit in a name.** A value carries its unit by its measure type and the
  file's unit assignment. `VolumeCY`, `WeightLb` and `CoatedArea_sf` are each a
  quantity written as text with its unit in the name.
- **Nothing to read in `Name` or `Description`.** A name says which element it is.
  A description is a note for a person. Neither holds a pay quantity, a station, a
  bid item number or a strength, because no reader parses them.
- **The class says what it is.** An element's IFC class and predefined type say
  what kind of thing it is. Do not record the class as a property.

## The table

The kernel field is the `bimforge.author` `Element` field, or the spec or layer-map key, that writes the slot.

| Kind of data | Where it goes in the IFC | Kernel field | Not here |
|---|---|---|---|
| **Pay quantity** (volume, area, length, count, weight) | The class's standard quantity set: `GrossVolume`, `NetVolume`, `GrossArea`, `NetSideArea`, `Length`, `Width`, `Height`, `Count`, `GrossWeight`, `OuterSurfaceArea`, `CrossSectionArea`. Or the geometry itself. The takeoff reads the names its contract lists; the class's other standard names are still right to write. | `quantities` (`volume_cf`, `area_sf`, `length_ft`, `width_ft`, `height_ft`, `count`, `section_sf`, `surface_sf`), `weight_lb`, `standard_qto` | A property (`VolumeCY`), `Description`, `Name` |
| **Pay item** (bid item, cost code, pay code) | An `IfcClassificationReference`: `Identification` is the code and `Name` its description, under an `IfcClassification` naming the system (`BidSchedule`, `MasterFormat`) | `classifications=["51-2.01"]`; the layer map's `classification` | `BidItem`, `PayItemCode` or `ItemNo` properties |
| **Pay unit and item number** | The takeoff map (`takeoff_map.yaml`), keyed by the code. Whether the bid schedule moves into the model is open (#589). | `generated_takeoff_map.yaml`; `--map` | A `PayUnit` property on every element |
| **What it is** | The IFC class, its `PredefinedType`, and an element type (`IfcWallType` and so on) named for the kind. `ObjectType` only with `PredefinedType` USERDEFINED. | `ifc_class`, `predefined_type`, `object_type`, `type_name`, `family_class` | An `IfcClass` property. A bare `IfcBuildingElementProxy`. |
| **Material** | An `IfcMaterial` (with its `Category`), as a layer set when the element is one constant-thickness layer | `material`, `material_category`, `layer_thickness_ft` | A `Material` text property |
| **Strength and grade** | Concrete: `Pset_ConcreteElementGeneral.StrengthClass` on the element, or `Pset_MaterialConcrete.CompressiveStrength` on its material. Reinforcing steel: the bar's type (`IfcReinforcingBarType` by size) and `Pset_MaterialSteel` on its material (`StructuralGrade` in IFC4X3). | `psets={"Pset_ConcreteElementGeneral": {"StrengthClass": "4000 psi"}}`; `bar_size` | `Description` ("... f'c 4000 psi") |
| **A sizing dimension that isn't a quantity** (a design H, a stem batter) | The family dictionary's dimension set, typed by the dictionary | `dimensions` | A project property with the unit in its name |
| **Station and offset** | The element's placement on the alignment, and the alignment itself in the file (`IfcAlignment`). Station ticks are `IfcAnnotation`. | spec `placement:` (`placed_on`), `StructureModel.alignments`, `station_annotation` | `Station` or `Sta_ft` properties, `Description`, `Name` |
| **Status** (new, existing, demolish, temporary) | The class's `Pset_<Class>Common.Status`. Reference geometry, such as existing ground, also carries no pay code. | `psets={"Pset_WallCommon": {"Status": "EXISTING"}}`; `classifications=[]` | A name prefix ("EX_") |
| **Stage** (when it is built, or removed) | An `IfcTask` with its `IfcTaskTime`. Its outputs are assigned by `IfcRelAssignsToProduct`, and its inputs by `IfcRelAssignsToProcess`. | the `stage-model` skill | A `Stage` or `Phase` property |
| **Citation** (the sheet, detail or standard plan it came from) | A standard plan: the class's `Pset_<Class>Common.Reference`. A sheet or detail: the spec, where each dimension group cites its `source:`, and the element's `Description` as prose. | `psets={"Pset_RailingCommon": {"Reference": "B11-51"}}`; `source:` in the spec's `params` | A number copied into a property "for reference" |
| **Assumption** | The spec's `assumptions: [{key, value, reason}]` (the gate refuses one without a reason), and the element's `Description` as prose | `assumptions`; `description` | A guessed number in a property |
| **What belongs together** (a run, its parts, a pit and its backfill) | `IfcRelAggregates` for a whole and its parts. `IfcGroup` for things selected together. | `part_of`; `StructureModel.groups`, `assemblies` | A `Run` or `Group` text property |

## Property set names

- **`Pset_` and `Qto_` are reserved for buildingSMART's templates.** Use one only
  for the template it names, with that template's property names, such as
  `Pset_WallCommon.Status` or `Qto_WallBaseQuantities.NetSideArea`. A custom set
  under either prefix looks standard to every reader, and is wrong.
- **A project set gets the project's or the firm's own prefix**, such as
  `Acme_Paving`. `BIMForge_` belongs to BIMForge's own sets.
- **A custom property is typed.** In `Element.psets`, write a
  `("length" | "area" | "volume", value)` pair, with the value in feet, so it is
  written as that IFC measure in the file's units. A bare float is written as an
  untyped `IfcReal`, which a reader can't convert.
- **First, ask whether it should be a property at all.** By the rule above,
  most numbers that seem to need a custom property are a quantity, a dimension or
  an element the model lacks.

## Checking it

`~/.estimating/bin/est-bim validate model.ifc` checks a file against the schema,
its rules and the takeoff contract (`docs/ifc-takeoff-contract.md`). `--ids` adds
an IDS document such as bimforge's `takeoff.ids`. Run it after every build and
treat each finding as work to do: fix the spec or the map and rebuild. Do not
argue a finding away.

BIMForge plans checks for the misplacements on this page, planned as warnings.
`est-bim validate` has no such mode yet:
- **Roadmap C.17 (BIMForge #211):** untyped measurements, properties that duplicate a
  quantity, and quantity-like property names.
- **BIMForge #227:** reserved set names, data in `Name` or `Description`,
  the class or a pay code written as a property, and weights with no mass unit.

Until they ship, check the table by eye when you review a model.

## Why this matters

On 2026-12-27, a survey of 189 IFC models written for real bids found 43,856 elements. Most were written by agent job scripts:
- 13,137 numeric properties carried their unit only in their name;
- about 3,100 elements had a pay quantity in `Description`;
- about 55 custom sets used the `Pset_` prefix;
- 15% of elements were `IfcBuildingElementProxy`, most with no `ObjectType`;
- pay items were written as properties beside, or instead of, the
  classification reference.

None of that data reaches a takeoff, a viewer's schedule or BidSheet.ai. Each
script that reads it has to know another script's private names.

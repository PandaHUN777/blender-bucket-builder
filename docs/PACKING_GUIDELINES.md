# Packing guidelines

Every rule and goal the packer follows, with its number, why, and where it came from. Short on
purpose; [DECISIONS.md](DECISIONS.md) has the long history and [PRINT_QUALITY.md](PRINT_QUALITY.md)
the reasons with published sources.

**Sources:** *Calvin* = the owner's decision, with its date. *Practitioner* = production experience
passed on in conversation. *Published* = a cited document (in PRINT_QUALITY.md). *Assumed* = a
reasonable default nobody has confirmed: a placeholder. Defaults are the panel's; the user can change
most of them.

## Hard rules (never broken)

| Rule | Number | Why | Source |
| --- | --- | --- | --- |
| No collisions | 0 overlap | Parts fuse | Obvious |
| Inside the volume: side walls and top | at least 0.001 mm in; the packer keeps 0.002 mm | Parts line to line with X/Y walls have caused trouble; better too strict than a printer rejecting a build | Calvin, 2026-11-19 |
| Inside the volume: floor | resting on z = 0 is allowed; placing tools keep 0.001 mm above it | Parts on the floor have never caused trouble | Calvin, 2026-11-19 |
| Gap between parts (PQ-01) | Clearance Between Parts, 5 mm | Heat sinters the powder between close parts | Practitioner; published (2 - 5 mm) |
| One clearance for checker and packer | the packer uses the checker's clearances when they are on (its own Gap, 3 mm, only otherwise) | A pack the packer calls clean must be clean to the checker | Calvin, 2026-11-19 |
| A gap within 0.05 mm of the minimum meets it | 1.45 mm counts as 1.5 mm | "My own solution was 1.5 mm" | Calvin, 2026-11-18 |
| Gap to the side walls (PQ-02) | Wall Gap, 5 mm | Powder near the walls cools differently | Practitioner; published (10 - 20 mm; one study disagrees) |
| Density limit (PQ-03) | Max Density, 10 % | Too dense overheats: warping, growth, fused powder. The packer builds higher rather than exceed it | Calvin, 2026-12-02 (10 %); published (8 - 12 %). Scenes where the value was never changed read the new default; a value the user set stays |
| Density is measured over the height the parts fill | lowest to highest point | Lifting a whole build changes nothing | Calvin (correction from production) |

## Checks in the Build Report

| Check | Number | Why | Source |
| --- | --- | --- | --- |
| Dense Layers | layers over the density target (Max Density) are a warning; only when none is, layers above the mean + 1.5 standard deviations are a softer note | A target should always be set; the statistical note only flags outliers | Calvin, 2026-12-02 (#64) |
| PQ-15 Sharp Density Change | more than 15 points of layer density within 5 mm, up or down, the empty powder above the build included | A dense layer under a near-empty one is a thermal shock; 20 % tapering to 0 over 5 - 10 mm is fine | Calvin's rule, 2026-12-02 (#63); 15 points and 5 mm proposed by Claude. A check only: the packer doesn't stagger tops yet |

## Soft goals (traded against each other)

The **Part Quality** slider (0 - 100 %, default 50 %) scales these; the hard rules stay at every
setting. The default 50 % is assumed.

| Goal | Number | Why | Source |
| --- | --- | --- | --- |
| Large flat face (PQ-05 to PQ-09) | from 2500 mm² (50 x 50 mm), the same in every rule | One size, so a face is large or not everywhere | Calvin, 2026-12-02 (the wall rule's 1000 mm² is gone) |
| PQ-05 Flat faces close: large flat faces of two parts facing each other | closer than 10 mm within 1 degree of parallel, 5 mm at 5 degrees, linear between; beyond 5 degrees they don't count. Distance from one face's center to the other's plane | "Elephant skin" | Calvin, 2026-12-02 (`PARALLEL_TIGHT_DEG`, `PARALLEL_LOOSE_DEG`, `NEAR_TIGHT_MM`, `NEAR_LOOSE_MM`) |
| PQ-06 Flat face by a wall: a large face facing a side wall | the same sliding rule as PQ-05, the face's center to the wall. The packer's soft goal uses it too (it used to count such faces anywhere) | Poor surfaces on faces along the walls | Calvin, 2026-12-02 (5 degrees; he also gave "10 degrees off can be 5 mm from a wall", being confirmed) |
| PQ-07 Flat face up: the capillary (meniscus) defect | within 1 degree of flat | Known defect on up-facing flat faces | Practitioner. Counts in the packer only above 50 % quality |
| PQ-09 Shallow face: tilted more than 1 but less than 10 degrees | 1 - 10 degrees | Stair-stepping, worse than the capillary defect; 10 degrees and more is fine | Calvin, 2026-11-19 |
| PQ-04 Even layers | soft per-layer cap of 50 %; parts lifted where that evens the layers | A crowded layer under an empty stretch is a bad build at any overall density | Practitioner; published. Keep Parts Low turns the lifting off (for builds filled by hand) |
| PK-01 Height matters near the top only | height counts 3 times as much in the top 10 % of the volume; less further down the higher the quality setting | 157 against 164 mm: nobody cares; 377 against 384 mm in a 380 mm bucket: a deal breaker | Practitioner (weights assumed) |
| PK-02 Big parts first | Goal: Big Parts First (default) | What's left over should be small parts: easier to fit in the next build | Practitioner |
| Room between parts at the end | spread toward Aim, 10 mm, within the packed height | Use spare room for clearance, without raising the build. Off with Leave Room for More Parts | Calvin approved, 2026-11-19 (10 mm is the "roomy" tier) |

All thresholds live in one table in code, `bucket_builder/pack/pq_rules.py` (Calvin, 2026-11-19: "one
central place"); a test keeps PRINT_QUALITY.md's copy in step.

## Orientation

| Rule | Number | Why | Source |
| --- | --- | --- | --- |
| Free rotation by default | 24 axis-aligned orientations | More orientations pack denser | Default since 2026-11-30; who chose it is not recorded |
| Which frame "axis-aligned" means | the part's principal axes, or its smallest bounding box when that box is under 90 % of the principal one | Open shapes (frames, trays) sat on a slant with a box up to twice their own | Claude's fix, 2026-11-26 (90 % assumed) |
| Other modes | About Z (30-degree steps), Fixed; a part's own setting overrides the panel | Parts whose orientation matters | Built |
| Tilt Off Axis (Arrange tool, not the packer) | large flat faces at least 20 degrees from every axis | Avoids PQ-06, PQ-07 and PQ-09 at once | Assumed, "a first rule, to refine" |

## How a pack proceeds

| Rule | Number | Why | Source |
| --- | --- | --- | --- |
| Box stage first | each part turned to its smallest box; boxes packed simply; the full voxel search only when that fails | The obvious first move, and fast | Calvin asked, 2026-11-30 |
| Rows of round parts | copies of one part laid side by side, each row in the dips of the one below | How an expert packs round sections; boxes alone left one out | Calvin's hand layout, 2026-11-30 |
| Overflow into new buckets | on by default; up to 12 buckets; only Pack From Scratch; each bucket gets the full time | Parts that don't fit go into a second bucket instead of waiting | Calvin, 2026-12-01 (on by default). Only Pack From Scratch, full time and 12: Claude, assumed |
| Sparse builds centered in XY | each bucket's layout moved as a whole to the middle in X and Y at the end; Center in Bucket, on by default; buckets with locked parts and Fix Issues are left alone | Builds are centered rather than pushed into a corner | Calvin, 2026-12-01 (#60). Setting, default and exceptions: Claude, assumed |

## Compare Layouts presets

| Preset | Settings | Why | Source |
| --- | --- | --- | --- |
| Print Quality First | quality 100 %, density at most 10 % | A lower density limit honestly splits a job; flat-face rules alone never cost a part | Idea: Calvin's colleague, 2026-12-01. 10 %: Calvin, 2026-12-02 |
| Fewest Buckets | quality 0 %, density up to 20 %, no final spread | As many parts per bucket as fit | 20 %: Calvin, 2026-12-01 |
| Current Settings | the panel's settings | A reference | Built |

How the choice between these is presented is a separate, open question: [PACKER_UX.md](PACKER_UX.md).

## Severity (to be ranked)

The print-quality rules are conservative: they need to be followed strictly only when print quality is
king (Calvin, 2026-12-02). A ranking by severity, so the packer knows which to relax first, is planned
([#61](https://github.com/calvin-young/blender-bucket-builder/issues/61)); until then the Part Quality
slider scales them together. Not yet ranked:

* PQ-03 Density limit
* PQ-04 Even layers
* PQ-05 Flat faces close
* PQ-06 Flat face by a wall
* PQ-07 Flat face up
* PQ-09 Shallow face
* PQ-15 Sharp density change (a check only)

## Known as rules, not built yet

PQ-10 interlocking parts, PQ-11 where in the bucket a part sits (published sources disagree),
PQ-12 to PQ-14, PK-06 repeat jobs keep their layout: see PRINT_QUALITY.md.

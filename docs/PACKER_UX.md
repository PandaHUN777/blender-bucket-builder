# How the packer presents its choices

What we chose and why, for the question the owner asked on 2026-12-01: **how should the user choose
between print quality and efficiency?** A dense build trades the two against each other: keeping
large flat faces off the walls and apart, and the density moderate, can cost a bucket; squeezing a
job into fewer buckets costs part quality.

**Status: the recommendation below was accepted by the owner on 2026-12-02** (not built yet). The
thresholds for a "meaningful" trade-off are still assumptions. What exists today is marked *built*; everything else is *planned* or only an option.

Related: [PACKING_GUIDELINES.md](PACKING_GUIDELINES.md) (the rules the packer follows),
[PRINT_QUALITY.md](PRINT_QUALITY.md) (why, with sources; PK-04 "Offer choices" is this question),
[DECISIONS.md](DECISIONS.md) ("One dial between part quality and packing density", "Compare
Layouts").

## What exists today (built)

- **Part Quality**, a slider from 0 to 100 % (default 50 %) in the Autopacking panel. It scales the
  soft goals: flat faces apart, off the walls and not facing up, even layers, and how much height
  counts. Gaps and the density limit hold at every setting.
- **Pack From Scratch** gives one layout, overflowing into new buckets when the parts don't fit.
- **Compare Layouts** (prototype, #59): packs the active bucket's parts for two or three goals at
  once, each in its own row of buckets, live, side by side. Goals: *Print Quality First* (quality
  100 %, density at most 8 %), *Fewest Buckets* (quality 0 %, density up to 20 %), *Current
  Settings*. A table lists each layout's buckets, tallest height, mean density and flat-face counts
  (by a wall, close pairs, facing up), with a Keep button.

## The options

Each option below: how it looks, who it suits, pros and cons, cost to build, and what it asks of the
engine. "Cost" is a rough size for the add-on work: small (a day or less), medium (a few days),
large (a week or more).

### (a) Three buttons: "Pack Optimizing PQ", "Pack Minimizing Buckets", "Pack Both and Let Me Decide"

- **Looks like:** three big buttons where Pack From Scratch is now.
- **Suits:** someone who knows before packing what this job needs.
- **Pros:** explicit; each button says what it does; the third is Compare Layouts with two goals.
- **Cons:** asks the user to decide before seeing any numbers, and most jobs have no real trade-off
  (everything fits one bucket either way), so the choice is often meaningless. Three buttons next
  to Keep Trying and Fix Issues crowd the panel.
- **Cost:** small. **Engine:** two existing presets; "both" is Compare Layouts.

### (b) A slider from quality to efficiency, one result

- **Looks like:** the Part Quality slider, alone.
- **Suits:** experts who know where they want to be for a kind of job.
- **Pros:** already built; one result; fine control.
- **Cons:** the user can't see what a position costs (does 70 % mean an extra bucket?) without
  packing again. Slider positions don't map to outcomes people care about ("one bucket or two").
- **Cost:** none. **Engine:** `problem.dial_settings(q)`.

### (c) One button with a good balance; an alternative offered only when the trade-off is real

- **Looks like:** Pack From Scratch as today. After the pack, usually nothing more. When a second
  layout would be meaningfully different (it saves a bucket, or clears many flat-face problems at a
  small cost), a line appears under the result: "Another layout fits in 1 bucket instead of 2, with
  12 more flat faces by a wall. Compare". Compare opens the side-by-side view.
- **Suits:** everyone by default; nobody is asked a question that doesn't matter.
- **Pros:** silent when there is nothing to decide; the choice comes with real numbers; experts lose
  nothing (the slider and Compare stay available).
- **Cons:** someone has to define "meaningful" (see below), and the engine has to pack a second
  layout to know, which costs time or cores. If the threshold is wrong, real trade-offs go unshown or
  trivial ones nag.
- **Cost:** medium. **Engine:** a second run with another preset (in parallel or after the first),
  and a function that compares two summaries (planned, see "Engine interface").

### (d) "Alternatively ...": the owner's open slot, filled below with (i) to (l)

### (e) Pack, then a strip of 2 or 3 compact layout cards to pick from

- **Looks like:** after packing, two or three small cards in the panel (or a popup), each with
  buckets, density, flat-face counts and height, maybe a thumbnail. Click one to see it, Keep to
  apply it.
- **Suits:** people who like to choose from a menu after seeing numbers.
- **Pros:** compact; numbers first; works on a laptop screen where rows of buckets don't fit.
- **Cons:** every pack runs two or three jobs; a thumbnail in a Blender panel is awkward (Blender
  draws images in panels poorly); without seeing the layouts in the viewport, an expert can't judge
  *where* the flat faces are.
- **Cost:** medium (cards), large with thumbnails. **Engine:** the same as Compare Layouts; the
  table it shows is already these cards in text form.

### (f) Constraint first: the user sets a limit, the packer optimizes the rest

- **Looks like:** "Must fit in [1] bucket(s)" or "Max density [10] %", then Pack. The packer gives
  the best quality within the limit, or says the limit can't be met.
- **Suits:** production, where the constraint is known (one printer slot tonight; a customer's
  density rule).
- **Pros:** speaks the user's language; one result; the density limit already works this way.
- **Cons:** "fit in N buckets" is not something the engine can aim for directly: it has to try
  densities or quality settings until the job fits (several runs, slower). An impossible limit needs
  a clear answer.
- **Cost:** medium for "max density" (exists as Max Density), large for "N buckets". **Engine:** a
  driver that searches the density limit or quality setting for the least that fits N buckets
  (planned).

### (g) The live side-by-side Compare Layouts view (today's prototype)

- **Looks like:** one row of buckets per goal, filling live; a table with Keep.
- **Suits:** an expert who wants to see the layouts themselves, and demos.
- **Pros:** built; the most honest view (you see every part); packing live is convincing.
- **Cons:** takes room in the scene (rows of buckets); every row runs a job, so each gets a share of
  the cores; it is a tool you have to know to open.
- **Cost:** built (the preset numbers and some open points in #59 remain). **Engine:** built.

### (h) Presets by job type (for example customer parts, prototypes, a repeat job)

- **Looks like:** a Job Type menu: "Customer parts" (quality first), "Prototypes" (fewest buckets),
  "Repeat job" (keep the layout), plus user presets.
- **Suits:** shops with stable job types and several operators who should pack alike.
- **Pros:** encodes a shop's practice once; new operators get it right.
- **Cons:** the names depend on the shop; one shop's "prototype" is another's "customer part". Needs
  a way to save and share presets.
- **Cost:** small for fixed presets, medium for user presets. **Engine:** named sets of settings,
  like `multi.ALTERNATIVES` today.

### (i) Follow-up buttons after the pack

- **Looks like:** after a pack that used two buckets: "Try to Fit in 1 Bucket". After a pack with
  many flat-face problems: "Try for Better Quality". Each runs one more pack from the current result
  and shows it next to it.
- **Suits:** a laptop user who doesn't want two jobs every time.
- **Pros:** costs nothing until asked; reads like an assistant's suggestion.
- **Cons:** the user waits a second time; it doesn't know whether the attempt will succeed.
- **Cost:** small. **Engine:** existing presets.

### (j) A background scout

- **Looks like:** (c), but the second layout is packed while the user looks at the first; the line
  "Another layout saves a bucket. Compare" appears when it's found.
- **Suits:** the workstation, where cores are spare.
- **Pros:** the default result comes as fast as today.
- **Cons:** a hint that turns up later is easy to miss; cores in use after the pack "finished".
- **Cost:** medium (a variant of (c)). **Engine:** the same as (c), run after the first job.

### (k) Quality where it matters: parts marked critical

- **Looks like:** mark some parts "Critical" (the parts list already has an Essential flag); those
  get the quality rules, the rest pack for efficiency.
- **Suits:** mixed jobs: a few visible customer parts among brackets.
- **Pros:** often the real answer; no global trade-off at all.
- **Cons:** the engine's flat-face goals are global today; per-part weights are new work. More to
  set up per job.
- **Cost:** large. **Engine:** per-part quality weights (planned; `Part.tier` and Essential exist
  but mean "place first", not "treat better").

### (l) A chart of all the trade-offs (a Pareto front)

- **Looks like:** a scatter plot of buckets or density against flat-face problems for many packs;
  pick a point.
- **Suits:** research and benchmarks, not daily packing.
- **Cons:** many runs; hard to read for most users. Not recommended for the panel.

## When is a trade-off "meaningful"?

Option (c) needs a rule. A proposal, with every number an **assumption** for the owner to set:

| Situation (alternative against the default) | Offer it? |
| --- | --- |
| It places parts the default left out | Always (fitting everything matters most, PK-01) |
| It uses at least one bucket fewer, everything placed | Yes |
| Same buckets; at least 5 fewer flat-face problems (PQ-05 + PQ-06 + PQ-07 together), and at least a third fewer | Yes (5 and a third assumed) |
| Same buckets; the default's tallest bucket is in the top 10 % of the volume and the alternative's isn't | Yes (PK-01: height counts near the top only; 10 % is the engine's `height_band`) |
| Same buckets; density lower by at least 2 percentage points | Yes, as a quality argument (2 points assumed) |
| A few mm of height far below the top, or a density difference under 1 point | No |
| It needs more buckets and is no better on quality | No |

Two cautions:

- **Fewer buckets must not mean breaking the user's own limit silently.** Fewest Buckets today
  raises the density limit to 20 %, above the panel's default of 12 %. If (c) offers such a layout,
  the line must say so ("at 18 % density, above your 12 % limit"), or the alternative stays within
  the user's limit (open question for the owner).
- **Counts are a rough measure.** Five small faces near a wall are not five large faces facing each
  other. Weighting by area is possible later; counts are what the Problems list shows today, so the
  numbers match what the user sees.

## Recommendation (accepted by the owner, 2026-12-02; planned)

1. **Default: (c).** Pack From Scratch packs at the balanced setting and stays quiet unless the rule
   above finds a real trade-off.
2. **The slider moves under Advanced.** It is the engine's existing quality weight
   (`dial_settings`), kept for experts who want a fixed point.
3. **When a real trade-off exists, (c) opens (g),** the side-by-side view, with the two layouts it
   already packed, so nothing is packed twice.
4. On a laptop, run the alternative after the default (j); on the workstation, in parallel. Which
   alternative to try follows from the default's result: it overflowed into several buckets, so try
   Fewest Buckets; it has many flat-face problems, so try Print Quality First.

Why: most jobs have no trade-off, so a question up front ((a), (h)) is usually noise; a slider alone
(b) hides what a position costs; (c) asks only when the answer matters and comes with numbers. (f)
and (h) remain good additions for production later.

## Engine interface

Every option above reduces to one thing: **run one or more pack jobs, each with its own settings,
and get back layouts with numbers.** The options differ only in how many jobs, which settings, and
how the results are shown.

| Option | Jobs | Settings |
| --- | --- | --- |
| (a), (h) | 1 or 2 | a named preset |
| (b) | 1 | `dial_settings(q)` |
| (c), (j), (i) | 1, then maybe 1 more | default, then a preset chosen from the first result |
| (e), (g) | 2 or 3 | presets |
| (f) | several | a search over the density limit or quality |
| (k) | 1 | per-part weights (planned) |

### What exists (built)

- **`pack/problem.py`**: `Settings` holds everything a job is given: volume, gaps, `max_density`,
  the flat-face weights, height weights, time budget. `dial_settings(q)` turns a quality value
  between 0 and 1 into those weights. `Part` is a mesh, a quantity and a rotation mode; `Result` is
  placements plus parts left out.
- **`pack/multi.py`**: `Overflow(parts, settings, ...)` packs into as many buckets as needed (up to
  `MAX_BUCKETS`, 12), with the same interface as a single job. `ALTERNATIVES` lists the Compare
  presets; `alternative_settings(key, settings)` returns a copy of the user's settings with a
  preset's goals. `summary(parts, placements, unplaced, vlo, vhi)` returns the numbers a layout is
  judged by: `buckets`, `placed`, `total`, `left`, `height` (tallest bucket), `density` (mean of
  the buckets), `walls` (PQ-06), `pairs` (PQ-05), `up` (PQ-07).
- **`pack/worker.py`**: runs one job in its own process. `write_job(folder, parts, settings, ...,
  overflow=12, workers=n, summary=True)` writes it; the worker writes `progress.json` as it goes
  (placements with their bucket, stage, and the summary at the end); a file `stop` stops it.
  `read_progress(folder)` reads it.
- **`compare.py`** (the add-on side): starts one worker per layout at once, splits the cores between
  them (`(cores - 2) // layouts`, at least one each), shows each row live, and Keep moves the parts
  to the chosen layout.

So, in short: `[(name, Settings)] -> one worker each -> [(placements, summary)]`. Any option is a
choice of that list plus a view.

### Small gaps (planned)

- **A judge for two summaries**, `multi.tradeoff(a, b)`, returning whether the trade-off is
  meaningful and the sentence to show ("1 bucket fewer, 12 more flat faces by a wall"). Needed by
  (c), (i), (j).
- **More in the summary:** the PQ-09 shallow-face count, each bucket's density (not only the mean),
  and whether a layout exceeds the user's own density limit.
- **Starting the second job later:** (c) on a laptop needs "pack this alternative now, from the same
  parts", which `compare.py` can do, but only for all layouts at once from the start.
- **Stopping a hopeless alternative early:** once it needs more buckets than the default and is no
  better on quality, stop it and free the cores.
- **A search driver for (f):** pack at a density limit or quality, check the bucket count, adjust,
  repeat; several runs, so it needs a time budget of its own.
- **Presets as data:** `ALTERNATIVES` is a fixed table with two fixed density numbers (8 % and 20 %,
  assumed); user or job-type presets (h) need a saved list of named settings.
- **Per-part quality weights** for (k): the flat-face goals are global today.

## Open questions for the owner

- Is (c) with (g) behind it the right default?
- The thresholds in the "meaningful" table.
- May an alternative go above the user's density limit to save a bucket, if it says so?
- Should Part Quality move under Advanced?

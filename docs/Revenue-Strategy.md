# Revenue Strategy — Combined Stack

Working notes from a strategy brainstorm on 2026-04-30. Covers what to do with
the integrated CAD + simulation + SaaS stack across the four repos, ordered
from "what we have" through "what to ship for revenue" to "open questions".

> The body below is the **2026-04-30 brainstorm, preserved as a snapshot.** Read
> the **Reassessment — 2026-06-26** section first; it supersedes the dated claims
> it cites.

---

## Reassessment — 2026-06-26

~2 months on, **~580 commits across the four repos** (cadquery ~100, RSA ~243,
SimServer ~238). The pattern is the headline:

> **The two endpoints of the wedge pipeline raced ahead; the integration middle
> didn't move.** cadquery meshing and FESolver solving advanced dramatically. The
> revenue-critical chain — *parameter binding → FEA execution → results store →
> PDF report → billing* — is essentially as unbuilt as it was on 2026-04-30. The
> bottleneck has moved from **solver capability** to **productization/integration.**

### Per-repo deltas (supersede the stack table and the FESolver section)

- **FESolver — no longer "linear-static only."** Native **contact** (semismooth-
  Newton / primal-dual active set is the *default*, plus penalty), **Coulomb
  friction** (consistent Alart–Curnier tangent shipping), **tied/bonded
  interfaces**, **surface loads** (pressure/traction), **multipoint constraints**,
  **axial preload**. 833 tests. Closed-form validations: thick-tube **Lamé**
  (drift ~0), plate **Kirsch/Kt**, **Hertz** sphere + cylinder-on-flat line
  contact (<1% on the half-width). Core Jacobian bug fixed. *Open risk:* the
  hardest **mutual** joints at scale and **multi-node friction with edge lift-off**
  still hit the active-set churn — so "contact" means the **converging envelope**
  (convex / one-sided / moderate scale), not "any joint." Contact was the doc's
  Phase-3 (month-24+) item; it's native now.
- **cadquery — STEP only** (no IGES). Grew into a general **STEP-in / good-mesh-out**
  front end: **geometric entity identity** (the source-agnostic *locator* — resolves
  *which* entity on any STEP by geometry, not a fragile face-ID), edge/vertex picking
  + local/contact mesh refinement, structured validity-gated hex, a STEP-import GUI,
  a real test suite, a showcase gallery. Meshing is **non-conformal** (one fragment
  per body, duplicate interface nodes) — the *correct* default for contact.
  **Named anchors compose with this, they don't compete** — see "Entity references"
  below. **Out of scope *in cadquery*:** HTTP service, `ParametricModel`, parameter
  bindings, and *authoring* anchor names (per `docs/Parametric-Assemblies-Plan.md`) —
  but cadquery *does* carry an externally-assigned name on the `meshEntityContainer`.
  The two starter templates are untracked, inert sketches consumed by no code.

### Entity references — name + geometric locator compose (not either/or)

My earlier framing of "geometric identity *over* named anchors" was wrong. They are
two layers of one mechanism, and together they *are* the strategy's "named anchors
propagated CAD → mesher → solver":

1. **RSA names the entity** (e.g. a face → `Loading-Face`) and captures the
   **geometric descriptor** needed to find it on the STEP model.
2. **RSA hands the cadquery mesher both** — the descriptor *and* the name.
3. **cadquery resolves the entity geometrically** (source-agnostic; names are never a
   *resolution* key) and **stamps the name onto the `meshEntityContainer`.**
4. The exported mesh's **named container flows to FESolver**, which applies the load
   (or BC) to `Loading-Face`. Same mechanism for **edges and vertices**.

So **geometry is the robust, source-agnostic *locator*; the name is the stable,
RSA-owned *label*.** cadquery already shipped the hard part (geometric resolution +
name-carrying containers); what's unbuilt is the **RSA → cadquery (name + descriptor)
handoff and the named-container → FESolver load wiring** — *planned, not done.* The
parametric-regen case (re-derive the descriptor when a parameter changes the geometry)
is the one remaining design question on top of this; the name persists, the locator is
re-derived.
- **RSA.Applications — the core; foundation grew ~40% (77K→108K LOC, ~4,668→~5,671
  tests).** Owns the domain model, **`RSA.Process`** (the execution substrate — see
  "three layers"), and the `coreplugins` adapters. Shipped since April:
  **Materials-Library** (end-to-end), mesh persistence, entity lifecycle.
  **Untouched:** **FEA execution** — `coreplugins/FESolverAdapter` is plan-only (epic
  F4–F9; FESolver named as the out-of-process CLI back-end, no adapter/results model in
  code) — and the **Layer-2 simulation-template + binding** (`SimulationTemplate` is a
  half-baked desktop experiment, likely replaced; the *concept* stays). **24 structural**
  entity types (+5 thermal), refinements only — no modal/dynamic added.
- **SimServer — the web-API exposure of RSA; the execution substrate is live.**
  SimServer surfaces **`RSA.Process`** (the Process/Port run model) and RSA's
  `coreplugins` adapters over a **web build→wire→seed→run client + unified 3D
  viewport**, with real multi-tenancy (JWT, Org/Individual, sharded SQLite, vault).
  **cadquery meshing already runs in the browser** through this (a `coreplugins`
  adapter exposed as a Process task) — so the **execution + parameterization substrate
  exists and works.** Missing: **no FESolver task yet, no results store/viewer, no
  async/queue** (runs are synchronous), **no billing.** **End-to-end browser run
  today:** upload CAD → build/wire/run a Process — but the only computation is
  **import + meshing**; no solve, no results. *(Correction to the earlier reassessment:
  Process/Port is **not** SimServer's own engine — it's `RSA.Process` web-exposed.
  Build `FESolverAdapter` in RSA `coreplugins` and SimServer picks it up.)*

### The architecture, corrected — three layers

The integration "gap" is smaller and clearer than the body below implies, because the
**execution substrate is already shipped.** The stack is three layers, all RSA-owned
with SimServer as the thin web exposure:

- **Layer 0 — execution substrate: `RSA.Process` (Process/Port), web-exposed by
  SimServer.** A Process runs a graph of tasks; Ports wire task I/O and seed values.
  Shipped and live — it already runs cadquery meshing in the browser. The `coreplugins`
  adapters (STEP, Gmsh, future **FESolver**) are the tasks a Process invokes. *Build the
  adapter in RSA `coreplugins`; SimServer surfaces it for free — there is no
  "SimServer vs RSA" choice.*
- **Layer 1 — "simulate a model":** one *concrete* model through a Process — materials +
  loads/BCs on named entities → mesh → **FESolver** → results. No template, no bindings.
  **Gaps:** `FESolverAdapter` (coreplugin), a **results model + viewer** (RSA `Field` +
  SimServer render), and the **named-entity handoff** ("Entity references", above). This
  is the first milestone: a concrete lug, end-to-end, in the browser.
- **Layer 2 — simulation template (the wedge/product):** the engineer-facing contract
  *above* one-or-more Processes — **inputs** (data + file), **expected outputs** (data +
  file), **metrics**, **requirements** (metric vs criterion → action on fail),
  **reports**. **`ParameterBinding` bridges template inputs → targets** (`cad.param`,
  `mesh.control`, `sim.control`, material…) *across* Processes — which is exactly why
  Ports (intra-Process) don't subsume it. `SimulationTemplate` (the half-baked desktop
  attempt) is likely replaced; the *concept* is the product.

The strategically important part: **Layer 2's metrics + requirements + report are the
product** — the jump from "a stress field" to a **code pass/fail and what to do if it
fails**, which is where willingness to pay (WTP) lives. `ParameterBinding` is what makes
it *parametric and reusable* — so it is **not** redundant; it simply sits on a substrate
(`RSA.Process`) that already exists, so the template *orchestrates and binds* rather than
re-implementing execution.

### The strategic shift

1. **Re-anchor effort on the integration layer, not solver features.** The phased
   solver plan (modal/iterative in Phase 2, contact-via-CalculiX in Phase 3) is
   backwards now — FESolver already has contact/friction. The next unit of effort
   is **wiring**, not solver capability. CalculiX/Code_Aster matter only for
   *plasticity / large-strain*, not contact.
2. **The path to end-to-end is shorter than the doc's "wrap as HTTP services."**
   Build the **`FESolverAdapter` in RSA `coreplugins`**; SimServer surfaces it as a
   Process task the same way it already surfaces cadquery meshing in the browser. This
   **supersedes** the doc's "wrap cadquery + FESolver as HTTP services / extract
   rsa-schema" plan — the substrate is already web-exposed.
3. **No "template abstraction" fork — it's a layering, not a choice.** Process/Port is
   the **execution substrate** (`RSA.Process`, Layer 0); the **simulation template** is
   the engineer-facing contract *above* it (Layer 2). They don't compete — see "three
   layers." (`SimulationTemplate` the *implementation* is half-baked and likely
   replaced; the *concept* stays.)
4. **Sequence by layer, not by "the binding gap."** The substrate is shipped, so the
   first milestone is **Layer 1 ("simulate a model"): adapter + results + entity
   handoff** — no template, no bindings. The **Layer-2 template + `ParameterBinding`**
   (the product — it carries metrics/requirements/report) comes second, built *on* the
   substrate. The binding is real and valuable; it is just not the *first* thing.
5. **Native contact is a new wedge + differentiator** — press-fits, Hertzian/bearing —
   vs every "linear-static-only" first-pass tool. Stay inside the converging envelope
   (see FESolver delta); don't lead with the (diverging) bolted joint.
6. **Still greenfield:** results store + browser results viewer, PDF report, billing
   (3 of the 5 Q1 priorities). **Validation is the bright spot** — closed-form
   benchmarks now pass, so "trust this number" has real backing (NAFEMS-specific
   still TBD).

### The wedge, re-ranked by willingness to pay (WTP)

The April candidates were ranked by *fit with the solver*. Re-ranking by
**willingness to pay (WTP)** — whether a customer will actually pay, and how much —
nearly **inverts** the list, because of a trap worth naming:

> **Solvability and salability are inversely correlated here.** The models FESolver
> solves *cleanest* are the ones with **closed-form solutions** — which is *why* they
> validate (plate Kt vs Kirsch, thick cylinder vs Lamé, Hertz). But the closed form is
> also why the customer doesn't need you: a Kt comes from Peterson's charts, a thick
> cylinder from a Lamé spreadsheet, Hertz from a handbook. **The property that makes a
> model trustworthy is the same one that makes it worthless as a paid service.**

So the closed-form showcases are **validation assets, not products** — use them to earn
trust, never to sell. Revenue lives **not in computing the number** but in the gap
between "too odd for a spreadsheet" and "don't want to drive full ANSYS":

1. **Non-standard geometry** the handbook chart doesn't cover (FESolver does arbitrary
   linear-static fine).
2. **The code-checked, stamped report** — engineers pay for the audit trail and
   liability cover, not the stress value. *The PDF is the product.*
3. **A required, recurring, consequential task** — code/liability pressure that forces
   trustworthy calcs repeatedly.

Re-ranked by WTP:

| Candidate | Contact? | WTP | Why |
|---|---|---|---|
| **Lifting lugs / padeyes** (custom, offshore/marine) | No | **High, demonstrated** | Non-standard geometry common; codes drive it (BTH-1, DNV, LOLER/OSHA); high-value projects; paid tools already exist. Single-part linear static + code pass/fail + stamped report — squarely in the converging envelope. |
| **Press-fit / interference-fit / bearing-seat** | Yes (convex — *converges*) | **Real, modest** | Assembly force / holding torque / contact pressure on stepped shafts where Lamé breaks down. The contact wedge that *both* converges *and* sells. |
| **Pressure-vessel local details** (nozzles/junctions) | No | **High but incumbent-owned** | Compress / PV Elite prove WTP, but they're deeply code-integrated; the FESolver-solvable slice is thin against them. Hard wedge. |
| **Racking / shelving** | No | **Niche** | Code market (RMI/ANSI), integrated incumbents. |
| **Sheet-metal brackets / fixtures** | No | **Low** | High volume, but engineers do these in minutes; not liability-critical. Freemium/SEO funnel, not a paid wedge. |
| **Plate-with-hole (Kt), bare Lamé, bare Hertz** | — | **~Zero** | Closed-form → the customer already has the answer free. **Validation assets, not products.** |
| **Bolted joint (full frictional contact)** | Yes (*diverges*) | n/a | The active-set churn case — don't lead with it. The *tied* version solves and can ship; full contact waits on the churn fix. |

**Don't lead the wedge with the bolted joint.** It's the hardest contact problem in the
catalog (mutual deformable, multiple interfaces, friction, at scale) — and the wedge
mostly doesn't need contact at all. Lead with **lifting lugs/padeyes** (highest WTP,
technically clean, single-part); prove contact later on **press-fits** (which
converge), not the joint.

**De-risk the WTP assumption before building the funnel.** Self-serve WTP for
first-pass structural FEA is *unproven* (the doc's own open pricing question). The
cheapest validation is the **consulting path (#6): land one paid engagement with a
rigging / offshore / lift-engineering firm.** It generates real revenue *and* tests the
report-as-product thesis against an actual payer before you build the SaaS around it.

*Caveat: the technical-fit calls here are firm (the solver envelope is known); the WTP
calls are reasoned, not researched. One customer-discovery conversation with a lifting
engineer outweighs this table.*

### Revised near-term path (replaces the integration "order of operations" below)

1. **Layer 1 — `FESolverAdapter` in RSA `coreplugins`** (SimServer surfaces it;
   FESolver already speaks JSON decks). The single highest-leverage step.
2. **Layer 1 — results store + browser results viewer** (RSA `Field` + SimServer
   render; greenfield, but small for one result type).
3. **Layer 1 — the named-entity handoff** (RSA names + descriptor → cadquery stamps the
   `meshEntityContainer` → FESolver), so loads/BCs land on the right faces.
   → *Milestone: a concrete lug, solved end-to-end in the browser, no template.*
4. **Layer 2 — wrap it as a simulation template:** inputs → `ParameterBinding` →
   the Process(es); **metrics + requirements** (code pass/fail) + a **PDF report**.
   This is the sellable wedge — lifting lugs/padeyes first. *(Plate-with-hole/Kt stays a
   validation asset, not the wedge — see "re-ranked by WTP.")*
5. **Free-tier + paid billing** in SimServer.

### Decisions still owed (new since April)

- **Parametric-regen entity references:** the name + geometric-locator pipeline (see
  "Entity references") is settled for a *fixed* STEP. Open: how the geometric descriptor
  is **re-derived when a parameter changes the geometry** (RSA re-picks, or an authored
  selector re-emits it). The name persists; only the locator regenerates. *(The only
  genuine fork here — "named anchors vs geometric identity" was false; they compose.)*
- **Layer-2 template implementation:** revive the salvageable parts of the half-baked
  `SimulationTemplate`, or build the template contract fresh on `RSA.Process`. Decide
  when Layer 1 is done — it does not gate the first milestone.
- **Param-consuming tasks for bindings:** Layer-2 `ParameterBinding` needs tasks that
  *consume* params — CAD-param regen, load/BC/material/mesh-control applied from a bound
  input. Some exist (meshing); a CAD-param regen Process task likely does not.

*(Resolved since the first reassessment — these were **not** forks: "where FEA execution
lives" is `RSA.Process` + `coreplugins`, web-exposed by SimServer; "Process vs
SimulationTemplate" is a layering, not a choice. See "three layers.")*

---

## The stack

Four repositories, vertically integrated:

| Repo | Role |
|---|---|
| `CADModel/cadquery` | Python parametric CAD authoring + STEP/IGES I/O + Gmsh meshing. The geometry input pipeline. |
| `RSA.Applications` | .NET 8 engineering app framework. ~77K LOC, ~4,668 passing tests. Owns the simulation domain model: `Model`, `Mesh`, `Material`, `Quantity`, `StructuralModel`, `ThermalModel`, **29 structural simulation entity types** (loads, BCs, ICs), `SimulationTemplate` (typed inputs/outputs/constants/documents), `SimulationStudio` (Avalonia desktop UI). |
| `SimServer` | ASP.NET + React multi-tenant SaaS server. JWT auth, Org/Individual tenancy with sharded SQLite, vault for CAD files, plans for FEA execution. |
| `FESolver` | Python linear-static FE solver. Tet4, Hex8, Hex8R (selective reduced integration), isotropic materials, sparse assembly via scipy COO→CSR, direct solver (`spsolve`), Richardson-extrapolation convergence study. |

> **Updated 2026-06-26 — two rows are stale:** `cadquery` is **STEP only** (no
> IGES); `FESolver` now also does **contact + friction + tied interfaces + surface
> loads + MPC** (833 tests). RSA is ~108K LOC / ~5,671 tests. See the Reassessment.

This is a SimScale/CAEplex-class stack — CAD authoring through cloud delivery —
that's unusually complete for a one-person or small-team product.

---

## What FESolver does (and doesn't)

> **Updated 2026-06-26:** stale. FESolver now has native **contact + Coulomb
> friction + tied interfaces + surface loads + MPC + axial preload** (the
> "Doesn't" list below moved contact into "Does"). See the Reassessment.

**Does:** linear-static structural analysis on tet/hex meshes with isotropic
materials. Mesh convergence study. Reasonable formulation quality.

**Doesn't:** nonlinear (large-disp, plasticity, contact); dynamic (modal,
transient, harmonic); thermal; anisotropic; shells/beams/plates; iterative
solvers (so caps somewhere around 0.5–1M DOFs before memory bites).

This matters because **linear static is ~60–70% of day-to-day engineering FEA
work**: brackets, mounts, lifting lugs, bolted joints, sheet-metal first pass,
rack/tray load cases, fixture design. The "rudimentary" solver is enough to
ship a real product if the wedge is chosen correctly.

---

## The six revenue paths considered

### 1. Vertical SaaS — narrow wedge *(strongest)*

Pick one engineering problem where a **templated** workflow beats a general-
purpose tool. Ship 1–3 `SimulationTemplate` instances with validated inputs,
outputs, and a PDF report generator. Frame the product as **"first-pass
structural in 60 seconds, browser-based"** — explicit about linear-static
scope, which kills the comparison to ANSYS.

- **Pricing:** $99–$499/seat/mo, or per-analysis credits ($5–$20/run).
- **Distribution:** content marketing on "how to size a [X]" queries; free
  tier (e.g., 5 runs/mo) with gated PDF reports.
- **Catch:** wedge-first lets you defer general-purpose solver work, but you
  still need a solver behind the template — for the chosen vertical only.

### 2. Template marketplace — "Excel for FEA"

Once the template runtime is solid, open it: senior engineers author validated
templates, junior engineers run them, you take 20–30%. Genuinely novel —
nobody has "Excel for FEA" with quantity validation, document attachments, and
audit trails baked in. `SimulationTemplate`'s typed `IValue`, `PropertyType`
registrar, and value-range constraints are 80% of the contract.

- **Catch:** two-sided market needs both sides; usually you seed one side as
  a service before the marketplace makes sense. Path #1 is the natural seed.

### 3. White-label / OEM the stack

License `RSA + SimServer + cadquery + FESolver` to CAD/PLM vendors who want
simulation but don't want a 5-year build. Revenue share or licensing fee.

- **Catch:** long sales cycle, you become a vendor's vendor. One deal can be
  worth >1,000 SaaS seats but lock-in is real.

### 4. On-prem enterprise license

A&D, nuclear, medical-device firms can't use SimScale because their geometry
is classified or ITAR-controlled. The SQLite-per-tenant + vault design is
already deploy-anywhere.

- **Pricing:** $25–150K/yr perpetual + 20% maintenance.
- **Catch:** long sales cycle, support burden. But durable revenue and few
  customers per dollar.

### 5. SimScale-style horizontal SaaS

Direct competition with SimScale, CAEplex, OnScale, Fusion 360 simulation.

- **Catch:** $50M+ TAM but you're 8 years behind. Realistic only with
  significant funding. Skip if bootstrapped.

### 6. Consulting on top of the platform

Use the stack as the engine for custom simulation portals (turbine OEM,
racking manufacturer, satellite-bus prime). $150–500K per engagement,
services margin, but every engagement also hardens the product.

- **Catch:** services revenue is lumpy and pulls focus from product. Useful
  only as a complement to a product motion.

---

## Solver: build vs. license

Decision: **don't license a commercial solver yet.** Reasons, in order:

1. **Royalties wreck SaaS margins.** Marc, Nastran, Abaqus, ANSYS-OEM deals
   typically cost $50–300/seat/mo or 15–30% of revenue. That kills the
   price-per-seat economics needed for path #1 or #2.
2. **Most won't license for public-cloud SaaS resale.** Even when they will,
   audit rights, exclusivity carve-outs, and minimum commits skew toward
   on-prem enterprise — fine for path #4 only.
3. **You don't need it for the wedge.** Linear static is enough.
4. **Shipping reveals which gaps customers actually pay for.** Don't pre-pay
   royalties for capability you might not need.

### Phased plan

**Phase 1 (0–12 months) — vertical wedge on FESolver alone.**
- Pick one vertical. Ship 3–5 templates with PDF report generation.
- Free tier + paid plans. Content marketing.
- Frame linear-static scope as a feature ("fast and explainable"), not a
  limitation.

**Phase 2 (12–24 months) — extend FESolver, don't license.**
- Add **modal analysis** (cheap step from `Ku=F` to `Ku=λMu`) and **harmonic
  response** — unlocks vibration-sensitive markets (electronics enclosures,
  drone airframes).
- Add **iterative solver** (CG with PyAMG preconditioner) to break the 1M-DOF
  ceiling.
- Add **orthotropic materials** (composites is a high-paying niche).

**Phase 3 (24+ months) — selective integration, not blanket license.**
- For nonlinear, contact, plasticity: integrate **CalculiX** (mature, accepts
  Abaqus-format input, MIT-style license) or **Code_Aster** (free, GPL —
  fine for SaaS-only delivery; check carefully if distributing on-prem).
- License a commercial solver **only** for an enterprise on-prem deal where
  the customer pays for the seat — pass-through, not your cost.

---

## Vertical wedge candidates

> **Updated 2026-06-26:** this table is ranked by *solver fit*. See **"The wedge,
> re-ranked by willingness to pay (WTP)"** in the Reassessment — ranking by WTP nearly
> inverts it (the closed-form-validated models are **validation assets, not products**),
> adds **press-fit/interference** as the converging contact wedge, and concludes
> **don't lead with the bolted joint** (lead with lifting lugs/padeyes).

All chosen for fit with linear-static + FESolver as it stands today:

| Vertical | Fit | Notes |
|---|---|---|
| **Bolted-joint sizing** | Good | Bonded-interface simplification. Plate stress + bolt axial check. |
| **Lifting lug** | Strong | Single-part, well-documented codes (ASME BTH-1, AISC). Clear pass/fail. |
| **Structural racking / shelving** | Good | Simple loads, clear allowables, large market (warehousing, retail). |
| **Sheet-metal bracket first-pass** | Strong | High volume, every mech engineer needs this weekly. |
| **Robot mounting fixture** | Niche | Smaller market but high willingness to pay (industrial automation). |
| **Lifting points / padeyes** | Strong | Code-driven, marine/offshore industry uses spreadsheets today. |
| **Rack/tray load cases** | Good | Adjacent to racking; data-center / telecom market. |

Two starter verticals already drafted in `app/templates/`:

- `bolted_joint/` — assembly of two `plate_with_hole` instances + bolt cylinder
- `lifting_lug/` — single-part lug with vertical lift load

---

## Recommended path forward

**Stack #1 + #6 first, with #4 as a parallel possibility. Skip #5 unless
funded.**

- The vertical wedge gives you a sharp value prop and a credible price point.
- Consulting funds the build and forces dogfooding templates against real
  customers.
- On-prem enterprise picks up customers SaaS can't serve (ITAR, classified,
  air-gapped).
- Marketplace (#2) becomes viable once 5+ vertical templates are live.
- White-label (#3) becomes viable once a single tenant deployment can stand
  up in <1 day.

### Quarter-one priorities

1. **Pick one vertical.** Bolted-joint or lifting-lug from the drafted set.
2. **Ship one template end-to-end** in a deployable form: parametric CAD →
   conformal mesh → FESolver → results extraction → PDF report.
3. **Validate against a known benchmark.** NAFEMS linear-static test cases
   are the standard. Trust matters; this is non-negotiable for a paid product.
4. **Set up a free-tier + paid-tier billing path** in SimServer.
5. **Buy E&O insurance** before the first paid customer. "Trust this number"
   + "structural" is a nervous combination; an EULA disclaimer is necessary
   but not sufficient.

---

## The architectural gap that gates all of this

> **Updated 2026-06-26:** this section over-frames the gap. The **execution +
> parameterization substrate (`RSA.Process` / Process-Port) is shipped** and
> web-exposed — see "The architecture, corrected — three layers" in the Reassessment.
> `ParameterBinding` is **not redundant**, but it's a **Layer-2** concern (template
> inputs → process targets, carrying metrics/requirements/report) built *on* that
> substrate — *not* the first milestone. The **named-anchor** half is the geometry
> *locator* + RSA-assigned *label* on the `meshEntityContainer` (see "Entity
> references"); "named anchors vs geometric identity" was a false fork — they compose.
> `SimulationTemplate` the implementation is half-baked and likely replaced; the
> *concept* (Layer 2) stays.

`SimulationTemplate.Inputs` today are typed values (Quantity, Boolean, etc.)
with no concept of **what an input drives**. To make a vertical template
work, an input must be able to drive at least four kinds of targets:

1. CAD parameters (drives parametric model regeneration)
2. Environment values (load magnitudes, BC values)
3. Material assignments (lookup in a material registry)
4. Mesh controls (element size, refinement)

Plus a fifth concern that becomes critical the moment CAD is parametric:

5. **Stable boundary anchors.** When geometry regenerates, OCCT face IDs
   reshuffle. A load bound to "Face #7" silently lands on the wrong face.
   This kills parametric FEA more often than any other single bug.
   Anchors must be **named** at part-authoring time and propagated through
   the `CADModelData` envelope, the mesher (as named element/node sets),
   and the solver (which references BCs by anchor name, not face ID).

### Architectural shape (sketched)

Two new concepts, both small:

- **`ParametricModel`** as a first-class resource. A registered parametric
  part or assembly with a published parameter schema and a published anchor
  list. Lives in the cadquery service (`GET /parts`, `GET /assemblies`),
  mirrored as a project-scoped resource in SimServer.
- **`ParameterBinding`** on `SimulationTemplate`. A simple mapping from a
  template input name to a target path: `cad.<param>`, `env.<path>`,
  `material.<region>`, `mesh.<setting>`. Resolved at run time by a
  registrar similar to the existing `PropertyTypesRegistrar`.

Sketches in `app/templates/<vertical>/parametric_model.json` and
`simulation_template.yaml` show the proposed shape against the two starter
verticals.

### Sequenced rollout

- **Phase 1** — parameter bindings only, no anchors yet. Hardcode anchor
  conventions for the first vertical.
- **Phase 2** — proper named anchors propagated through the pipeline.
  Unlocks templates with multiple constrained/loaded faces.
- **Phase 3** — template authoring UI in SimulationStudio (defer until 3–5
  templates are hand-authored as JSON/YAML).

---

## Combined interface — how the four repos present as one product

> **Updated 2026-06-26:** the "wrap cadquery + FESolver as HTTP services" path is
> superseded — and the integration is simpler than this section assumes. **SimServer is
> the thin web-API exposure of RSA**; `RSA.Process` (Process/Port) + the `coreplugins`
> adapters are already web-exposed and run cadquery meshing in the browser. Build
> **`FESolverAdapter` in RSA `coreplugins`** and SimServer surfaces it for free — no
> HTTP-service wrap, no `rsa-schema` extraction needed. The order of operations below is
> replaced by the Reassessment's "Revised near-term path" (Layer 1 → Layer 2).

`RSA.CADAdapter` already has both `LocalCADModelImportService` (in-process)
and `HttpCADModelImportService` (remote HTTP). `SimServer.ModelController`
already routes uploads through `CADModelImport.FindProvider(file)`. The
architecture is half-way there.

### Three integration layers

1. **Contract — versioned schema package.** Publish `CADModelData`,
   `SimulationTemplate`, `MeshData` as a versioned package (NuGet + PyPI,
   semver). All four repos depend on a pinned version. Eliminates the
   single largest source of drift today (the camelCase + `modelTypeValue`
   memories exist precisely because this contract is fragile).
2. **Service boundary.** Wrap `cadquery` and `FESolver` as long-running HTTP
   services. SimServer calls cadquery via the existing
   `HttpCADModelImportService` adapter. Same docker-compose for everything.
3. **One web UI.** Every cadquery + FESolver capability becomes a React
   feature. Auto-generate parameter forms from `GET /parts` schemas.

### Repo strategy

Three repos + shared schema package. Don't merge; don't monorepo
preemptively. Revisit only if cross-repo PRs become routine.

### Naming / branding

Pick one product name; do this last. Audit user-facing strings (UI, error
messages, PDF reports) for `cadquery` / `RSA` / `SimServer` leaks before
the first external user sees the product. CLI tools can keep their
technical names (`fesolver`, `step_to_cadmodeldata`).

### Order of operations (~1 quarter)

1. Extract `rsa-schema` package (~1–2 weeks).
2. Wrap cadquery as a service behind the existing `HttpCADModelImportService`
   slot (~3–4 weeks).
3. Add parametric authoring to the React client (~2–3 weeks once #2 lands).
4. Wrap FESolver and wire into a `SimulationTemplate` execution path
   (~3–4 weeks).
5. Single brand + single deployment artifact (~1 week).

---

## Open questions and gating concerns

- **Validation/QA story.** Does FESolver pass the standard NAFEMS linear-
  static benchmarks today? If yes, lead with that. If no, that's the first
  work item before any commercial pitch.
- **Liability / insurance.** E&O coverage for engineering software, plus a
  clear EULA disclaimer that the user is the responsible engineer.
- **Pricing experimentation.** $99–$499/seat/mo is a wide range. The
  natural way to narrow it is per-analysis credits during the free-tier
  period — observe what users do, then anchor monthly seats accordingly.
- **Distribution.** SEO content on "how to size a [X]" is the cheapest
  acquisition channel for a self-serve engineering tool. Underrated.
  Engineers Google for solutions; if your template is the Google answer,
  you win.
- **GTM for path #4 (on-prem enterprise).** Different motion entirely from
  SaaS — direct sales, RFP responses, security questionnaires, FedRAMP /
  ITAR / NIST 800-171 compliance work. Don't try to do this and SaaS in
  parallel from a standing start; sequence them.

---

## Decision summary

> **Updated 2026-06-26:** "solver build vs license" → even more firmly **build**
> (contact is native). "Architectural gap" → reframed: the **execution substrate
> (`RSA.Process`) is shipped**; the work is Layer 1 (FESolverAdapter + results + entity
> handoff) then Layer 2 (the simulation template + `ParameterBinding`). "Combined
> interface" → build the FESolverAdapter in RSA `coreplugins`; SimServer (thin web
> exposure) picks it up — no HTTP-service wrap, no fork. See the three-layer model in
> the Reassessment.

| Question | Decision |
|---|---|
| Which revenue path first? | Vertical SaaS (#1) + opportunistic consulting (#6). |
| Solver: build, license, or hybrid? | Build (extend FESolver). License only on customer-paid on-prem. |
| First vertical? | TBD — bolted-joint or lifting-lug, both drafted. |
| Combined interface approach? | Three repos + shared schema; cadquery and FESolver wrapped as HTTP services; one React UI. |
| Architectural gap to close first? | Parameter bindings on `SimulationTemplate`; named anchors deferred to Phase 2. |
| When to consider path #5 (horizontal SaaS)? | Only with funding. |

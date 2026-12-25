# 3SE Ontology

> A formal, shared vocabulary that aligns concepts across system, safety, and security engineering — one language for all disciplines.

## What is this?

The 3SE Ontology is the semantic foundation of the [3SE framework](https://www.3se.info/) — System, Safety & Security Engineering.

It defines the core concepts used across the three engineering disciplines and maps them explicitly to the terms found in the standards and frameworks that practitioners already work with.

The ontology is published as machine-readable JSON-LD entries and browsable at [www.3se.info/3se-onto/](https://www.3se.info/3se-onto/).

## Why a dedicated ontology?

Engineering projects draw simultaneously from systems engineering standards (ISO/IEC/IEEE 15288, ISO/IEC/IEEE 24765), safety standards (ISO 26262), security standards (ISO/SAE 21434), requirements frameworks (IREB CPRE), agile frameworks (SAFe), and testing vocabularies (IEEE 1012, ISTQB).

Each of these sources defines its own terms, often covering the same concepts with subtly different scope, framing, or intent. Without an explicit alignment layer, engineers from different disciplines must constantly translate across vocabularies — silently accumulating misunderstandings that surface late, as integration failures or compliance gaps.

The 3SE Ontology addresses this directly by:

1. **Defining** 3SE terms with precision — each concept is defined once, unambiguously, with explicit scope notes where needed.
2. **Mapping** each 3SE term to its closest counterparts across referenced standards using SKOS semantic relations.

## How 3SE terms relate to referenced standards?

Every 3SE term is compared to one or more definitions from the referenced standards. The nature of each relationship is encoded using SKOS mapping properties:

| Relation            | Meaning                                                                                       |
|---------------------|-----------------------------------------------------------------------------------------------|
| `skos:exactMatch`   | The definitions are functionally equivalent and interchangeable in most contexts.             |
| `skos:closeMatch`   | Strong conceptual overlap but not interchangeable — framing, scope, or method differs.        |
| `skos:broadMatch`   | The 3SE term is narrower — the referenced definition is broader and subsumes it.              |
| `skos:narrowMatch`  | The 3SE term is broader — it generalizes beyond the constraints of the referenced definition. |
| `skos:relatedMatch` | The concepts are associatively related but not hierarchically aligned.                        |

## How 3SE terms relate to BFO 2.0?

Beyond mapping to engineering standards, 3SE terms are progressively anchored in the [Basic Formal Ontology (BFO) 2.0](https://basic-formal-ontology.org/) via `subClassOf`, declaring which top-level BFO category a term instantiates (e.g. Disposition, Role, Object, Generically Dependent Continuant, Process), either directly or transitively through a parent 3SE term. This grounds the 3SE vocabulary in a top-level ontology with well-defined formal semantics — in particular BFO's strict divide between continuants (entities that persist through time) and occurrents (entities that unfold through time) — and surfaces inconsistencies that informal definitions alone would miss.

`subClassOf` is reserved for this formal BFO subsumption. Structural relations specific to 3SE (`allocates`, `isComposedOf`, `produces`, `consumes`, ...) are typed separately in `properties/` and are not required to respect the BFO continuant/occurrent divide, since they express engineering-level mappings (e.g. responsibility assignment, traceability) rather than formal ontological claims.

| 3SE term                 | BFO 2.0 class                            |
|--------------------------|------------------------------------------|
| Activity                 | Process                                  |
| Attribute                | Quality                                  |
| Event                    | Process                                  |
| Exchange                 | Generically dependent continuant         |
| Feature                  | Disposition                              |
| Flow                     | Generically dependent continuant         |
| Function                 | Function                                 |
| Functional element       | Fiat object part                         |
| Material entity          | Material entity                          |
| Physical element         | Object                                   |
| Physical interface       | Two-dimensional continuant fiat boundary |
| Site                     | Site                                     |
| Stakeholder              | Role                                     |
| State                    | Disposition                              |
| System                   | Role                                     |
| System element           | Role                                     |
| System element interface | Role                                     |
| System interface         | Role                                     |

## How 3SE properties relate to RO?

3SE properties defined in `properties/` are progressively aligned with the [OBO Relation Ontology (RO)](https://oborel.github.io/) via `subPropertyOf`. This positions 3SE relations within a shared formal property hierarchy — enabling interoperability with other OBO Foundry ontologies and making the semantics of each relation explicit.

| 3SE property | RO property |
|---|---|
| elicits | causally upstream of |
| hosts | location of |
| triggers | causally upstream of |

## Domains

The ontology is organised into ten engineering domains. Each domain is a `skos:Collection` that groups the 3SE analyses in scope of one area of the 3SE maturity evaluation method.

| Domain                                                  | Scope                                                                                                                                                                                                                                                                                                                        |
|---------------------------------------------------------|------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **Business engineering**                                | Decomposition and allocation of stakeholder goals into features and attributes, the value they deliver, the actors supporting them, the interdependent actors influencing them, and the opportunities and risks arising from the system's milieu.                                                                            |
| **Requirements engineering**                            | Specification of stakeholder requirements from features and attributes, and their refinement into system requirements.                                                                                                                                                                                                       |
| **System engineering**                                  | Operational activities and system functions, their allocation into functional, physical and system architecture (functional elements, physical elements, system elements, their interfaces and states), and the system attributes contributing to stakeholder goals.                                                         |
| **Risk engineering**                                    | Identification, assessment, treatment and monitoring of risk, encompassing safety risk (hazards and hazardous situations) and security risk (assets and threatening situations), including their residual risk and cross-discipline interactions.                                                                            |
| **Asset engineering**                                   | Identification of the products and services that realise system features, their internal structuring into product elements and service means, and the releases through which they are delivered.                                                                                                                             |
| **Project engineering**                                 | Planning and execution breakdown of a release into the project delivering it, the iterations completing that project, the epics assigned to each iteration, and the tasks realising them.                                                                                                                                    |
| **Verification, validation and acceptance engineering** | Confirmation that development deliverables pass their maturity or assessment gates (verification), that system requirements and constraints are satisfied by validation cases (validation), and that stakeholder goals are satisfied by acceptance cases (acceptance).                                                       |
| **Variability and configuration engineering**           | Identification and management of variability in system features, functions, and architecture elements, encompassing variation points, variants, and constraints on their combinations, and the definition of configurations that bind a specific selection of base entities and variants into a realised product or service. |
| **Knowledge engineering**                               | Analysis of ontologies and their concepts, their breakdown and relationships, the entities they denote, and their representation in concept models.                                                                                                                                                                                                                                                                                                              |
| **Processes engineering**                               | *(in progress)*                                                                                                                                                                                                                                                                                                              |

## Structure
```
axioms/         — SWI-Prolog axioms: generated facts, generic rules and 3SE integrity checks
domains/        — one JSON-LD file per engineering domain (skos:Collection)
terms/          — one JSON-LD file per term (3SE and external)
references/     — one JSON-LD file per bibliographic reference
properties/     — one JSON-LD file per typed relation (allocates, produces, fires, shapes, activates, frames, triggers, elicits, involves, characterizes, ...)
schemas/        — JSON Schema files for validation
scripts/        — CI/CD pipeline scripts
.github/        — GitHub Actions workflows
```

Each entry is a JSON-LD file conforming to the `skos:Concept` type, identified by a time-ordered UUIDv7-suffixed slug URI under `https://www.3se.info/3se-onto/`. Fields are validated automatically on every push.

## Releases

The ontology is published continuously at [www.3se.info/3se-onto/](https://www.3se.info/3se-onto/), which always reflects the current state of `main`.

All shapes are displayed as an interactive graph at [www.3se.info/3se-onto/shapes/](https://www.3se.info/3se-onto/shapes/): classes are the nodes, the constrained relations the edges (solid when at least one value is required), plus the `subClassOf` links (hollow arrow) along which shapes are inherited, with a search, a filter by relation and a panel listing the shapes of the selected class. Each term page opens with a "Shapes" section showing the same graph limited to the shapes that involve that term.

The SHACL files that models built with the ontology are validated against (e.g. by `3se-mcp`) are generated from the `hasShape` field of the terms and published with the site, in Turtle: `https://www.3se.info/3se-onto/shapes/3se-shapes.ttl` (the shapes) and `https://www.3se.info/3se-onto/shapes/3se-vocabulary.ttl` (the terms as classes and the typed properties, each labelled with its title, with the class hierarchy, so that a shape targeting a class also applies to the instances of its subclasses; give it to the validator with the shapes, e.g. `pyshacl -s 3se-shapes.ttl -e 3se-vocabulary.ttl model.ttl`; its labels give the IRI of each term and property, to type the elements of a model and name its relations). Each release snapshot carries its own copy under `<major>-<minor>/shapes/`.

Each release additionally gets a permanent, frozen snapshot at `https://www.3se.info/3se-onto/<major>-<minor>/` — e.g. [www.3se.info/3se-onto/1-0/](https://www.3se.info/3se-onto/1-0/) for release `1.0`. A snapshot never changes once published: it captures the ontology exactly as it stood at that release's tag. Every page includes a version switcher for moving between the latest site and any past release.

Term, reference, and property identifiers (`@id`) are permanent and version-independent — they always resolve under the unversioned `https://www.3se.info/3se-onto/terms/...` base regardless of which release introduced or last touched them. Only the browsable release snapshots are versioned; identifiers never are.

A release is cut by tagging a commit `<major>.<minor>` (e.g. `1.0`) and pushing the tag, which triggers the `Release ontology site` GitHub Actions workflow.

## Status management

Every entry in `terms/`, `domains/`, and `properties/` carries a `status` field that tracks its editorial maturity. 
The script `scripts/manage_statuses.py` automates status promotions after each release, comparing each file against the latest `X.Y` tag:

| Current `status` | Current `entryModified` vs Release `entryModified` | Release `status` | Action                                       |
|------------------|----------------------------------------------------|------------------|----------------------------------------------|
| `reviewed`       | unchanged                                          | any              | → `approved`                                 |
| `draft`          | any                                                | any              | → `reviewed`                                 |
| any              | any                                                | `draft`          | → `reviewed`                                 |
| `reviewed`       | changed                                            | any              | no change *(review done for next release)*   |
| `approved`       | any                                                | any              | no change *(approval done for next release)* |

## Contributing

The ontology is community-driven. To propose a new term, correct a definition, or add a mapping to a standard not yet covered, please create an issue.

---

© 2022 3SE — System, Safety & Security Engineering · [www.3se.info](https://www.3se.info/)

![CC_BY-NC-ND](https://www.3se.info/CC_BY-NC-ND.png)


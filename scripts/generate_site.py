#!/usr/bin/env python3
# Generates a static HTML site for the 3SE ontology under _site/.
#
# Output structure:
#   _site/
#     index.html                          — searchable index of all terms & references
#     terms/<stem>/index.html             — HTML page for each term
#     terms/<stem>/index.jsonld           — raw JSON-LD for linked data clients
#     references/<stem>/index.html        — HTML page for each reference
#     references/<stem>/index.jsonld      — raw JSON-LD for linked data clients
#     shapes/index.html                   — interactive graph of the shapes of the terms
#     shapes/3se-shapes.ttl               — SHACL shapes (hasShape of the terms)
#     shapes/3se-vocabulary.ttl              — terms and properties (labelled) and the class hierarchy
#
# Content negotiation:
#   Each HTML page embeds a <script type="application/ld+json"> block and a
#   JS snippet that redirects non-browser user-agents to index.jsonld.

import argparse
import json
import re
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

import generate_shacl

TERMS_DIR = Path("terms")
REFERENCES_DIR = Path("references")
PROPERTIES_DIR = Path("properties")
DOMAINS_DIR = Path("domains")
SITE_DIR = Path("_site")

# Root-relative path prefix for all internal browsing links (nav, breadcrumbs,
# cross-links between entries). Defaults to the live "latest" site root.
# A release build overrides this to "/3se-onto/<x>-<y>" via --base-path so the
# resulting snapshot is self-contained and never links out to the live site.
# This is purely a browsing concern — it never affects the @id identifiers
# below, which stay permanent across every release (see BASE_IRIS).
SITE_ROOT = "/3se-onto"

# Set via --version on a release build. When set, rendered pages show a banner
# marking the page as an archived, frozen snapshot.
VERSION_LABEL: str | None = None

# Set via --versions. The full list of published release versions (dot form,
# e.g. ["1.0", "1.1"]), used to populate the version-switcher dropdown on
# every page. A snapshot's dropdown reflects the versions known at the time
# it was built — already-archived snapshots are frozen and are not patched
# retroactively when a later release is published.
KNOWN_VERSIONS: list[str] = []

SEP = " &nbsp;&middot;&nbsp; "  # separator used between inline link lists

# Base IRIs for @id identifiers. These are permanent and version-independent —
# they must NEVER be parameterized by release, so that a term's identity URI
# keeps resolving forever regardless of which release introduced or last
# touched it. Only SITE_ROOT (browsing links) varies per release build.
BASE_IRIS: dict[str, str] = {
    "terms": "https://www.3se.info/3se-onto/terms/",
    "references": "https://www.3se.info/3se-onto/references/",
    "properties": "https://www.3se.info/3se-onto/properties/",
    "domains": "https://www.3se.info/3se-onto/domains/",
}

TERM_STATUS_LABELS: dict[str, tuple[str, str]] = {
    "draft": ("Draft", "#9ca3af"),
    "under review": ("Under Review", "#f59e0b"),
    "reviewed": ("Reviewed", "#3b82f6"),
    "under approval": ("Under Approval", "#8b5cf6"),
    "approved": ("Approved", "#10b981"),
    "standard": ("Standard", "#059669"),
}

# Property entries share the same plain-string status values as terms.
# They are intentionally resolved via TERM_STATUS_LABELS in resolve_status().

BIBO_STATUS_LABELS: dict[str, tuple[str, str]] = {
    "bibo:draft": ("Draft", "#9ca3af"),
    "bibo:forthcoming": ("Forthcoming", "#f59e0b"),
    "bibo:peerReviewed": ("Peer Reviewed", "#3b82f6"),
    "bibo:published": ("Published", "#059669"),
    "bibo:rejected": ("Rejected", "#ef4444"),
    "bibo:unpublished": ("Unpublished", "#9ca3af"),
}

SKOS_MATCH_LABELS: dict[str, str] = {
    "exactMatch": "Exact match",
    "closeMatch": "Close match",
    "broadMatch": "Broad match",
    "narrowMatch": "Narrow match",
    "relatedMatch": "Related match",
}

BIBO_TYPE_LABELS: dict[str, str] = {
    "bibo:Book": "Book",
    "bibo:AcademicArticle": "Academic Article",
    "bibo:Article": "Article",
    "bibo:Standard": "Standard",
    "bibo:Report": "Report",
    "bibo:Webpage": "Webpage",
    "bibo:Website": "Website",
    "bibo:Thesis": "Thesis",
    "bibo:Proceedings": "Proceedings",
    "bibo:TechnicalDocument": "Technical Document",
}

# Human-readable labels for structural breakdown relation fields rendered on term pages.
BREAKDOWN_RELATION_LABELS: dict[str, str] = {
    "isComposedOf": "Composed of",
    "isRepresentedBy": "Represented by",
    "allocates": "Allocates",
    "canBe": "Can be",
    "hosts": "Hosts",
    "isBoundedBy": "Bounded by",
}

# Human-readable labels for role relation fields rendered on term pages.
ROLE_RELATION_LABELS: dict[str, str] = {
    "isResponsibleFor": "Responsible for",
    "isAccountableFor": "Accountable for",
    "isSupporting": "Supporting",
}

# Human-readable labels for exposure relation fields rendered on term pages.
EXPOSURE_RELATION_LABELS: dict[str, str] = {
    "exposes": "Exposes",
}

# Human-readable labels for flow/data relation fields rendered on term pages.
FLOW_RELATION_LABELS: dict[str, str] = {
    "produces": "Produces",
    "consumes": "Consumes",
    "conveys": "Conveys",
}

# Human-readable labels for evaluation relation fields rendered on term pages.
EVALUATION_RELATION_LABELS: dict[str, str] = {
    "evaluates": "Evaluates",
    "validates": "Validates",
}

# Human-readable labels for state-transition relation fields rendered on term pages.
STATE_TRANSITION_RELATION_LABELS: dict[str, str] = {
    "fires": "Fires",
}

# Human-readable labels for variability relation fields rendered on term pages.
VARIABILITY_RELATION_LABELS: dict[str, str] = {
    "isVariantOf": "Variant of",
}

# Human-readable labels for context/causal relation fields rendered on term pages.
CONTEXT_CAUSAL_RELATION_LABELS: dict[str, str] = {
    "shapes": "Shapes",
    "activates": "Activates",
    "frames": "Frames",
    "triggers": "Triggers",
    "elicits": "Elicits",
    "involves": "Involves",
    "characterizes": "Characterizes",
}

# Human-readable labels for denotation/instantiation/elaboration relation fields rendered on term pages.
# denotes is a scalar string (functional); isInstantiatedBy is an array (many-to-many);
# elaborates is a scalar string (the term Concept); expresses is a scalar string
# (the term Understanding).
DENOTATION_RELATION_LABELS: dict[str, str] = {
    "denotes": "Denotes",
    "isInstantiatedBy": "Instantiated by",
    "elaborates": "Elaborates",
    "expresses": "Expresses",
}


# ---------------------------------------------------------------------------
# Data helpers
# ---------------------------------------------------------------------------

def load_json(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        print(f"  warning: could not load {path}, skipping.", file=sys.stderr)
        return None


def load_directory(directory: Path) -> list[dict]:
    if not directory.exists():
        return []
    entries = []
    for fp in sorted(directory.glob("*.json")):
        data = load_json(fp)
        if data is not None:
            data["_stem"] = fp.stem
            entries.append(data)
    return sorted(entries, key=lambda e: e.get("title", "").lower())


def split_terms(terms: list[dict]) -> tuple[list[dict], list[dict]]:
    se3 = [t for t in terms if t.get("title", "").endswith("- 3SE")]
    other = [t for t in terms if not t.get("title", "").endswith("- 3SE")]
    return se3, other


def agent_names(field) -> list[str]:
    if not field:
        return []
    if isinstance(field, dict):
        field = [field]
    return [a.get("name", "") for a in field if isinstance(a, dict) and a.get("name")]


def stem_from_uri(uri: str) -> str:
    return uri.rstrip("/").rsplit("/", 1)[-1]


def href_for_uri(uri: str) -> str:
    for dir_name, base in BASE_IRIS.items():
        if uri.startswith(base):
            stem = uri[len(base):]
            return f"{SITE_ROOT}/{dir_name}/{stem}/"
    return uri


def is_internal_uri(uri: str) -> bool:
    return any(uri.startswith(b) for b in BASE_IRIS.values())


def bibo_type_label(type_field) -> str:
    if not type_field:
        return ""
    types = [type_field] if isinstance(type_field, str) else type_field
    bibo = [t for t in types if t.startswith("bibo:")]
    if not bibo:
        return ""
    specific = [t for t in bibo if t != "bibo:Document"] or bibo
    return BIBO_TYPE_LABELS.get(specific[0], specific[0].replace("bibo:", ""))


def resolve_status(entry: dict) -> tuple[str, str, str]:
    """Return (raw_key, display_label, color) for a term, property, or reference entry.

    Terms and properties use plain string status values (e.g. "draft", "approved").
    References use bibo:status CURIE values (e.g. "bibo:published").
    Both cases are resolved here so callers need no special-casing.
    """
    status = entry.get("status", "")
    # Plain-string status — covers terms AND properties
    if status and status in TERM_STATUS_LABELS:
        label, color = TERM_STATUS_LABELS[status]
        return status, label, color
    # bibo:status CURIE — covers references
    if status and status in BIBO_STATUS_LABELS:
        label, color = BIBO_STATUS_LABELS[status]
        return status, label, color
    return status, "", ""


def build_reference_index(references: list[dict]) -> dict[str, dict]:
    return {r["@id"]: r for r in references if "@id" in r}


def build_superclass_index(terms: list[dict]) -> dict[str, list[dict]]:
    """
    Return a mapping of URI -> list of term entries that declare that URI
    as their subClassOf. Used to compute the inverse superClassOf relation.
    """
    index: dict[str, list[dict]] = {}
    for term in terms:
        val = term.get("subClassOf")
        if not val:
            continue
        uris = [val] if isinstance(val, str) else val
        for uri in uris:
            index.setdefault(uri, []).append(term)
    return index


def build_represents_index(terms: list[dict]) -> dict[str, list[dict]]:
    """
    Return a mapping of URI -> list of term entries that declare that URI
    as their isRepresentedBy target.  Used to compute the inverse 'represents'
    relation: if A isRepresentedBy B, then B represents A.
    """
    index: dict[str, list[dict]] = {}
    for term in terms:
        val = term.get("isRepresentedBy")
        if not val:
            continue
        uris = [val] if isinstance(val, str) else val
        for uri in uris:
            index.setdefault(uri, []).append(term)
    return index


def build_allocated_by_index(terms: list[dict]) -> dict[str, list[dict]]:
    """
    Return a mapping of URI -> list of term entries that declare that URI
    as an allocates target. Used to compute the inverse 'allocated by'
    relation: if A allocates B, then B is allocated by A.
    """
    index: dict[str, list[dict]] = {}
    for term in terms:
        val = term.get("allocates")
        if not val:
            continue
        uris = [val] if isinstance(val, str) else val
        for uri in uris:
            index.setdefault(uri, []).append(term)
    return index


def build_hosted_by_index(terms: list[dict]) -> dict[str, list[dict]]:
    """
    Return a mapping of URI -> list of term entries that declare that URI
    as a hosts target. Used to compute the inverse 'hosted by'
    relation: if A hosts B, then B is hosted by A.
    """
    index: dict[str, list[dict]] = {}
    for term in terms:
        val = term.get("hosts")
        if not val:
            continue
        uris = [val] if isinstance(val, str) else val
        for uri in uris:
            index.setdefault(uri, []).append(term)
    return index


def build_bounds_index(terms: list[dict]) -> dict[str, list[dict]]:
    """
    Return a mapping of URI -> list of term entries that declare that URI
    as an isBoundedBy target. Used to compute the inverse 'bounds'
    relation: if A isBoundedBy B, then B bounds A.
    """
    index: dict[str, list[dict]] = {}
    for term in terms:
        val = term.get("isBoundedBy")
        if not val:
            continue
        uris = [val] if isinstance(val, str) else val
        for uri in uris:
            index.setdefault(uri, []).append(term)
    return index


def build_component_of_index(terms: list[dict]) -> dict[str, list[dict]]:
    """
    Return a mapping of URI -> list of term entries that declare that URI
    as an isComposedOf target. Used to compute the inverse 'component of'
    relation: if A isComposedOf B, then B is a component of A.
    """
    index: dict[str, list[dict]] = {}
    for term in terms:
        val = term.get("isComposedOf")
        if not val:
            continue
        uris = [val] if isinstance(val, str) else val
        for uri in uris:
            index.setdefault(uri, []).append(term)
    return index


def build_evaluated_by_index(terms: list[dict]) -> dict[str, list[dict]]:
    """
    Return a mapping of URI -> list of term entries that declare that URI
    as an evaluates target. Used to compute the inverse 'evaluated by'
    relation: if A evaluates B, then B is evaluated by A.
    """
    index: dict[str, list[dict]] = {}
    for term in terms:
        val = term.get("evaluates")
        if not val:
            continue
        uris = [val] if isinstance(val, str) else val
        for uri in uris:
            index.setdefault(uri, []).append(term)
    return index


def build_validated_by_index(terms: list[dict]) -> dict[str, list[dict]]:
    """
    Return a mapping of URI -> list of term entries that declare that URI
    as a validates target. Used to compute the inverse 'validated by'
    relation: if A validates B, then B is validated by A.
    """
    index: dict[str, list[dict]] = {}
    for term in terms:
        val = term.get("validates")
        if not val:
            continue
        uris = [val] if isinstance(val, str) else val
        for uri in uris:
            index.setdefault(uri, []).append(term)
    return index


def build_fired_by_index(terms: list[dict]) -> dict[str, list[dict]]:
    """
    Return a mapping of URI -> list of term entries that declare that URI
    as a fires target. Used to compute the inverse 'fired by' relation:
    if A fires B, then B is fired by A.
    """
    index: dict[str, list[dict]] = {}
    for term in terms:
        val = term.get("fires")
        if not val:
            continue
        uris = [val] if isinstance(val, str) else val
        for uri in uris:
            index.setdefault(uri, []).append(term)
    return index


def build_has_variant_index(terms: list[dict]) -> dict[str, list[dict]]:
    """
    Return a mapping of URI -> list of term entries that declare that URI
    as an isVariantOf target. Used to compute the inverse 'has variant'
    relation: if A isVariantOf B, then B has variant A.
    """
    index: dict[str, list[dict]] = {}
    for term in terms:
        val = term.get("isVariantOf")
        if not val:
            continue
        uris = [val] if isinstance(val, str) else val
        for uri in uris:
            index.setdefault(uri, []).append(term)
    return index




def build_shaped_by_index(terms: list[dict]) -> dict[str, list[dict]]:
    """
    Return a mapping of URI -> list of term entries that declare that URI
    as a shapes target. Inverse: if A shapes B, then B is shaped by A.
    """
    index: dict[str, list[dict]] = {}
    for term in terms:
        val = term.get("shapes")
        if not val:
            continue
        uris = [val] if isinstance(val, str) else val
        for uri in uris:
            index.setdefault(uri, []).append(term)
    return index


def build_activated_by_index(terms: list[dict]) -> dict[str, list[dict]]:
    """
    Return a mapping of URI -> list of term entries that declare that URI
    as an activates target. Inverse: if A activates B, then B is activated by A.
    """
    index: dict[str, list[dict]] = {}
    for term in terms:
        val = term.get("activates")
        if not val:
            continue
        uris = [val] if isinstance(val, str) else val
        for uri in uris:
            index.setdefault(uri, []).append(term)
    return index


def build_framed_by_index(terms: list[dict]) -> dict[str, list[dict]]:
    """
    Return a mapping of URI -> list of term entries that declare that URI
    as a frames target. Inverse: if A frames B, then B is framed by A.
    """
    index: dict[str, list[dict]] = {}
    for term in terms:
        val = term.get("frames")
        if not val:
            continue
        uris = [val] if isinstance(val, str) else val
        for uri in uris:
            index.setdefault(uri, []).append(term)
    return index


def build_triggered_by_index(terms: list[dict]) -> dict[str, list[dict]]:
    """
    Return a mapping of URI -> list of term entries that declare that URI
    as a triggers target. Inverse: if A triggers B, then B is triggered by A.
    """
    index: dict[str, list[dict]] = {}
    for term in terms:
        val = term.get("triggers")
        if not val:
            continue
        uris = [val] if isinstance(val, str) else val
        for uri in uris:
            index.setdefault(uri, []).append(term)
    return index


def build_elicited_by_index(terms: list[dict]) -> dict[str, list[dict]]:
    """
    Return a mapping of URI -> list of term entries that declare that URI
    as an elicits target. Inverse: if A elicits B, then B is elicited by A.
    """
    index: dict[str, list[dict]] = {}
    for term in terms:
        val = term.get("elicits")
        if not val:
            continue
        uris = [val] if isinstance(val, str) else val
        for uri in uris:
            index.setdefault(uri, []).append(term)
    return index


def build_involved_in_index(terms: list[dict]) -> dict[str, list[dict]]:
    """
    Return a mapping of URI -> list of term entries that declare that URI
    as an involves target. Inverse: if A involves B, then B is involved in A.
    """
    index: dict[str, list[dict]] = {}
    for term in terms:
        val = term.get("involves")
        if not val:
            continue
        uris = [val] if isinstance(val, str) else val
        for uri in uris:
            index.setdefault(uri, []).append(term)
    return index


def build_characterized_by_index(terms: list[dict]) -> dict[str, list[dict]]:
    """
    Return a mapping of URI -> list of term entries that declare that URI
    as a characterizes target. Inverse: if A characterizes B, then B is characterized by A.
    """
    index: dict[str, list[dict]] = {}
    for term in terms:
        val = term.get("characterizes")
        if not val:
            continue
        uris = [val] if isinstance(val, str) else val
        for uri in uris:
            index.setdefault(uri, []).append(term)
    return index


def build_denoted_by_index(terms: list[dict]) -> dict[str, list[dict]]:
    """
    Return a mapping of URI -> list of term entries that declare that URI
    as their denotes target. Inverse: if A denotes B, then B is denoted by A.
    Note: denotes is a scalar string (functional), not an array.
    """
    index: dict[str, list[dict]] = {}
    for term in terms:
        val = term.get("denotes")
        if not val:
            continue
        uri = val if isinstance(val, str) else None
        if uri:
            index.setdefault(uri, []).append(term)
    return index


def build_instantiates_index(terms: list[dict]) -> dict[str, list[dict]]:
    """
    Return a mapping of URI -> list of term entries that declare that URI
    as an isInstantiatedBy target. Inverse: if A isInstantiatedBy B, then B instantiates A.
    """
    index: dict[str, list[dict]] = {}
    for term in terms:
        val = term.get("isInstantiatedBy")
        if not val:
            continue
        uris = [val] if isinstance(val, str) else val
        for uri in uris:
            index.setdefault(uri, []).append(term)
    return index


def build_elaborated_by_index(terms: list[dict]) -> dict[str, list[dict]]:
    """
    Return a mapping of URI -> list of term entries that declare that URI
    as their elaborates target. Inverse: if A elaborates B, then B is elaborated by A.
    Note: elaborates is a scalar string, not an array.
    """
    index: dict[str, list[dict]] = {}
    for term in terms:
        val = term.get("elaborates")
        if not val:
            continue
        uris = [val] if isinstance(val, str) else val
        for uri in uris:
            index.setdefault(uri, []).append(term)
    return index


def build_expressed_by_index(terms: list[dict]) -> dict[str, list[dict]]:
    """
    Return a mapping of URI -> list of term entries that declare that URI
    as their expresses target. Inverse: if A expresses B, then B is expressed by A.
    Note: expresses is a scalar string, not an array.
    """
    index: dict[str, list[dict]] = {}
    for term in terms:
        val = term.get("expresses")
        if not val:
            continue
        uris = [val] if isinstance(val, str) else val
        for uri in uris:
            index.setdefault(uri, []).append(term)
    return index


def build_responsible_role_index(terms: list[dict]) -> dict[str, list[dict]]:
    """
    Return a mapping of URI -> list of role term entries that declare that URI
    as an isResponsibleFor target. Inverse: if role A isResponsibleFor B, then B has A as responsible role.
    """
    index: dict[str, list[dict]] = {}
    for term in terms:
        val = term.get("isResponsibleFor")
        if not val:
            continue
        uris = [val] if isinstance(val, str) else val
        for uri in uris:
            index.setdefault(uri, []).append(term)
    return index


def build_accountable_role_index(terms: list[dict]) -> dict[str, list[dict]]:
    """
    Return a mapping of URI -> list of role term entries that declare that URI
    as an isAccountableFor target. Inverse: if role A isAccountableFor B, then B has A as accountable role.
    """
    index: dict[str, list[dict]] = {}
    for term in terms:
        val = term.get("isAccountableFor")
        if not val:
            continue
        uris = [val] if isinstance(val, str) else val
        for uri in uris:
            index.setdefault(uri, []).append(term)
    return index


def build_supporting_role_index(terms: list[dict]) -> dict[str, list[dict]]:
    """
    Return a mapping of URI -> list of role term entries that declare that URI
    as an isSupporting target. Inverse: if role A isSupporting B, then B has A as supporting role.
    """
    index: dict[str, list[dict]] = {}
    for term in terms:
        val = term.get("isSupporting")
        if not val:
            continue
        uris = [val] if isinstance(val, str) else val
        for uri in uris:
            index.setdefault(uri, []).append(term)
    return index


def build_terms_index(terms: list[dict]) -> dict[str, dict]:
    """Return a mapping of @id URI -> term data for all terms."""
    return {t["@id"]: t for t in terms if "@id" in t}


def build_referenced_terms_index(
        terms: list[dict], properties: list[dict]) -> dict[str, list[dict]]:
    """Return a mapping of reference URI -> list of term/property entries that
    declare that URI in their isReferencedBy field."""
    index: dict[str, list[dict]] = {}
    for entry in terms + properties:
        val = entry.get("isReferencedBy")
        if not val:
            continue
        uris = [val] if isinstance(val, str) else val
        for uri in uris:
            index.setdefault(uri, []).append(entry)
    return index


def build_skos_match_inverse_index(terms: list[dict]) -> dict[str, dict[str, list[dict]]]:
    """
    Return a mapping of URI -> {match_property -> list of terms declaring it}.
    Used to render inverse SKOS navigation on external/standard term pages:
    if 3SE term A declares A --broadMatch--> B, B's page shows "Broad match of: A".
    """
    index: dict[str, dict[str, list[dict]]] = {}
    for term in terms:
        for prop in ("exactMatch", "closeMatch", "broadMatch", "narrowMatch", "relatedMatch"):
            val = term.get(prop)
            if not val:
                continue
            uris = [val] if isinstance(val, str) else val
            for uri in uris:
                index.setdefault(uri, {}).setdefault(prop, []).append(term)
    return index


def split_properties(properties: list[dict]) -> tuple[list[dict], list[dict]]:
    """Split properties into 3SE properties and other (external) properties.

    A 3SE property has a title ending with '- 3SE', mirroring split_terms().
    """
    se3 = [p for p in properties if p.get("title", "").endswith("- 3SE")]
    other = [p for p in properties if not p.get("title", "").endswith("- 3SE")]
    return se3, other


def clean_jsonld(entry: dict) -> dict:
    return {k: v for k, v in entry.items() if not k.startswith("_")}


# ---------------------------------------------------------------------------
# Shared CSS — matches www.3se.info visual language
# ---------------------------------------------------------------------------

SHARED_CSS = """
@import url('https://fonts.googleapis.com/css2?family=Playfair+Display:ital,wght@0,400;0,700;0,900;1,400&family=DM+Sans:wght@300;400;500&display=swap');

*, *::before, *::after { box-sizing: border-box; margin: 0; padding: 0; }

:root {
  --white:     #ffffff;
  --bg:        #f4f7fb;
  --bg2:       #e8f0f9;
  --border:    #c5d5e8;
  --border2:   #b0c4de;
  --text:      #0d1b2a;
  --text2:     #2e4057;
  --muted:     #6b7f96;
  --muted2:    #9ca3af;
  --accent:    #1a5faa;
  --link:      #1a5faa;
  --link-h:    #134d8c;
  --green:     #059669;
  --amber:     #d97706;
  --mono:      'JetBrains Mono', 'Courier New', monospace;
  --sans:      'DM Sans', system-ui, sans-serif;
  --radius:    4px;
  --max-w:     1080px;
  --ink:       #0d1b2a;
  --ink-mid:   #2e4057;
  --ink-light: #6b7f96;
  --rule:      #c5d5e8;
}

html { font-size: 16px; scroll-behavior: smooth; }

body {
  background: var(--white);
  color: var(--text);
  font-family: var(--sans);
  font-weight: 400;
  line-height: 1.7;
  -webkit-font-smoothing: antialiased;
}

a { color: var(--link); text-decoration: none; }
a:hover { color: var(--link-h); text-decoration: underline; }

/* ── Nav — matches www.3se.info exactly ── */
header {
  position: fixed;
  top: 0; left: 0; right: 0;
  z-index: 100;
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 1.2rem 4rem;
  background: rgba(244, 247, 251, 0.92);
  backdrop-filter: blur(10px);
  border-bottom: 1px solid var(--rule);
}
.header-inner { display: contents; }
.brand { display: flex; align-items: center; gap: 1rem; }
.logo {
  font-family: 'Playfair Display', serif;
  font-size: 1.4rem;
  font-weight: 900;
  letter-spacing: -0.02em;
  color: var(--ink);
  text-decoration: none !important;
  align-items: center;
}
.logo span { color: var(--accent); }
header nav {
  display: flex;
  gap: 2.5rem;
  list-style: none;
  align-items: center;
}
header nav a {
  text-decoration: none;
  font-size: 0.85rem;
  font-weight: 500;
  letter-spacing: 0.08em;
  text-transform: uppercase;
  color: var(--ink-mid);
  transition: color 0.2s;
}
header nav a:hover { color: var(--accent); text-decoration: none; }

.version-switcher {
  background: var(--white);
  border: 1px solid var(--border2);
  border-radius: var(--radius);
  padding: .3rem .55rem;
  font-family: var(--mono);
  font-size: .72rem;
  color: var(--text2);
  cursor: pointer;
  outline: none;
}
.version-switcher:focus { border-color: var(--text); }

/* ── Main ── */
main {
  max-width: var(--max-w);
  margin: 0 auto;
  padding: 5rem 2rem 5rem;
}

@media (max-width: 900px) {
  header { padding: 1rem 1.5rem; }
  header nav { display: none; }
}

/* ── Breadcrumb ── */
.breadcrumb {
  font-size: .8rem;
  color: var(--muted);
  margin-bottom: 2rem;
  display: flex;
  align-items: center;
  gap: .5rem;
}
.breadcrumb a { color: var(--muted); }
.breadcrumb a:hover { color: var(--text); text-decoration: none; }
.breadcrumb span { color: var(--muted2); }

/* ── Typography ── */
h1 { font-family: 'Playfair Display', serif; font-size: 2rem; font-weight: 700; letter-spacing: -.02em; line-height: 1.2; }
h2 { font-size: 1.1rem; font-weight: 600; letter-spacing: -.01em; }
h3 { font-size: .75rem; font-weight: 600; text-transform: uppercase;
     letter-spacing: .08em; color: var(--muted); }

/* ── Badge ── */
.badge {
  display: inline-flex;
  align-items: center;
  padding: .15rem .55rem;
  border-radius: 999px;
  font-family: var(--mono);
  font-size: .68rem;
  font-weight: 500;
  letter-spacing: .04em;
  text-transform: uppercase;
  border: 1px solid currentColor;
}

/* ── Section divider ── */
.section-label {
  font-size: 0.7rem;
  font-weight: 500;
  letter-spacing: 0.2em;
  text-transform: uppercase;
  color: var(--accent);
  margin-bottom: 1.2rem;
  display: flex;
  align-items: center;
  gap: 0.8rem;
}
.section-label::before {
  content: '';
  display: inline-block;
  width: 1.5rem;
  height: 1px;
  background: var(--accent);
}

/* ── Blockquote definition ── */
.definition {
  font-size: 1.1rem;
  line-height: 1.75;
  color: var(--text2);
  border-left: 3px solid var(--text);
  padding-left: 1.25rem;
  margin: 1.5rem 0;
}

/* ── Relations table ── */
.relations-table { width: 100%; border-collapse: collapse; }
.relations-table td {
  padding: .5rem .75rem;
  border-bottom: 1px solid var(--border);
  font-size: .9rem;
  vertical-align: top;
}
.relations-table td:first-child {
  font-family: var(--mono);
  font-size: .75rem;
  color: var(--muted);
  white-space: nowrap;
  width: 130px;
  padding-top: .6rem;
}
.relations-table tr:last-child td { border-bottom: none; }

/* ── Bib table ── */
.bib-table { width: 100%; border-collapse: collapse; }
.bib-table td {
  padding: .45rem .75rem;
  border-bottom: 1px solid var(--border);
  font-size: .88rem;
  vertical-align: top;
}
.bib-table td:first-child {
  font-family: var(--mono);
  font-size: .72rem;
  color: var(--muted);
  white-space: nowrap;
  width: 110px;
  padding-top: .55rem;
}
.bib-table tr:last-child td { border-bottom: none; }

/* ── Code block ── */
.code-block {
  background: var(--bg);
  border: 1px solid var(--border);
  border-radius: var(--radius);
  padding: 1.25rem 1.5rem;
  overflow-x: auto;
  font-family: var(--mono);
  font-size: .78rem;
  line-height: 1.7;
  color: var(--text2);
}

/* ── Card ── */
.card {
  border: 1px solid var(--border);
  border-radius: var(--radius);
  padding: 1.5rem 1.75rem;
  margin-top: 1.5rem;
}

/* ── Search / filter bar ── */
.filter-bar {
  display: flex;
  gap: .75rem;
  flex-wrap: wrap;
  align-items: center;
  margin-bottom: 1.5rem;
}
.filter-bar input,
.filter-bar select {
  background: var(--white);
  border: 1px solid var(--border2);
  border-radius: var(--radius);
  padding: .5rem .85rem;
  font-family: var(--sans);
  font-size: .88rem;
  color: var(--text);
  outline: none;
  transition: border-color .15s;
}
.filter-bar input { flex: 1; min-width: 220px; }
.filter-bar input:focus,
.filter-bar select:focus { border-color: var(--text); }
.filter-bar select { cursor: pointer; }

/* ── Index table ── */
.index-table { width: 100%; border-collapse: collapse; }
.index-table thead tr {
  border-bottom: 2px solid var(--text);
}
.index-table thead th {
  text-align: left;
  padding: .5rem .75rem;
  font-family: var(--mono);
  font-size: .7rem;
  font-weight: 600;
  color: var(--muted);
  letter-spacing: .08em;
  text-transform: uppercase;
  white-space: nowrap;
}
.index-table tbody tr {
  border-bottom: 1px solid var(--border);
  transition: background .1s;
}
.index-table tbody tr:hover { background: var(--bg); }
.index-table tbody td {
  padding: .65rem .75rem;
  font-size: .9rem;
  vertical-align: top;
}
.index-table tbody td.desc {
  color: var(--muted);
  font-size: .83rem;
  max-width: 360px;
}

/* ── Entry listing ── */
.entry-list { list-style: none; }
.entry-list li {
  padding: 1rem 0;
  border-bottom: 1px solid var(--border);
}
.entry-list li:last-child { border-bottom: none; }
.entry-list .entry-title { font-weight: 500; font-size: .95rem; }
.entry-list .entry-desc {
  color: var(--muted);
  font-size: .85rem;
  margin-top: .15rem;
}

/* ── Provenance ── */
.provenance {
  margin-top: 2rem;
  padding-top: 1rem;
  border-top: 1px solid var(--border);
  font-family: var(--mono);
  font-size: .73rem;
  color: var(--muted2);
}

/* ── Footer — matches www.3se.info ── */
footer {
  background: var(--ink);
  color: rgba(255,255,255,0.4);
  text-align: center;
  padding: 2rem 4rem;
  font-family: 'DM Sans', sans-serif;
  font-size: 0.82rem;
  letter-spacing: 0.04em;
}
footer a { color: rgba(255,255,255,0.5); text-decoration: none; }
footer a:hover { color: var(--white); text-decoration: none; }
"""

CONNEG_SCRIPT = """
<script>
(function() {
  var ua = (navigator && navigator.userAgent) ? navigator.userAgent : '';
  if (ua && !ua.includes('Mozilla') && !ua.includes('AppleWebKit')) {
    window.location.replace('./index.jsonld');
  }
})();
</script>
"""


def render_version_switcher() -> str:
    """
    Render a <select> dropdown letting readers jump between the live
    "latest" site and any archived release snapshot.

    Always jumps to absolute, unversioned-root paths (/3se-onto/... or
    /3se-onto/<x>-<y>/...) regardless of which snapshot is currently being
    browsed, so it works the same from any page. Reflects KNOWN_VERSIONS as
    passed at build time — an already-archived snapshot's dropdown is frozen
    with whatever versions existed when it was built (see KNOWN_VERSIONS).
    Returns an empty string when no release has been published yet.
    """
    if not KNOWN_VERSIONS:
        return ""

    def sort_key(v: str) -> tuple[int, int]:
        major, _, minor = v.partition(".")
        try:
            return (int(major), int(minor))
        except ValueError:
            return (0, 0)

    current_value = "/3se-onto/"
    options = ['<option value="/3se-onto/">Latest</option>']
    for v in sorted(set(KNOWN_VERSIONS), key=sort_key, reverse=True):
        value = f'/3se-onto/{v.replace(".", "-")}/'
        options.append(f'<option value="{value}">{v}</option>')
        if VERSION_LABEL == v:
            current_value = value

    options_html = "\n      ".join(options).replace(
        f'value="{current_value}"', f'value="{current_value}" selected', 1
    )

    return (
        '<select class="version-switcher" '
        'onchange="if (this.value) window.location.href = this.value;" '
        'aria-label="Select ontology release version">\n'
        f'      {options_html}\n'
        '    </select>'
    )


def html_shell(title: str, body: str, jsonld: dict | None = None,
               description: str = "") -> str:
    meta_desc = f'<meta name="description" content="{description}">' if description else ""
    ld_script = ""
    if jsonld:
        ld_script = (
                '<script type="application/ld+json">'
                + json.dumps(jsonld, ensure_ascii=False)
                + "</script>"
        )
    conneg = CONNEG_SCRIPT if jsonld else ""
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    version_banner = ""
    if VERSION_LABEL:
        version_banner = (
            '<div style="background:#fff7ed;border:1px solid #fde68a;border-radius:var(--radius);'
            'padding:.6rem 1rem;text-align:center;font-size:.82rem;color:#92400e;margin-bottom:2rem">'
            f'You are viewing archived release <strong>{VERSION_LABEL}</strong> — '
            'this snapshot is frozen and will not change. '
            '<a href="/3se-onto/" style="color:#92400e;text-decoration:underline">Go to latest</a>'
            '</div>'
        )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>3SE — Ontology — {title}</title>
  {meta_desc}
  <style>{SHARED_CSS}</style>
  <script src="https://cdn.jsdelivr.net/npm/mermaid/dist/mermaid.min.js"></script>
  <script>mermaid.initialize({{startOnLoad:true, theme:'neutral'}});</script>
  {ld_script}
</head>
<body>
{conneg}
<header>
  <div class="header-inner">
    <div class="brand">
      <a class="logo" href="https://www.3se.info/index.html">
        <svg width="28" height="28" viewBox="0 0 340 340" fill="none" xmlns="http://www.w3.org/2000/svg" style="display:inline-block;vertical-align:middle;margin-right:8px;">
            <!-- Outer edges -->
            <g stroke="#1a5faa" stroke-width="14" stroke-linejoin="round">
              <line x1="170" y1="30" x2="50"  y2="270"/>
              <line x1="170" y1="30" x2="290" y2="270"/>
              <line x1="170" y1="30" x2="170" y2="220"/>
              <line x1="50"  y1="270" x2="290" y2="270"/>
              <line x1="50"  y1="270" x2="170" y2="220"/>
              <line x1="290" y1="270" x2="170" y2="220"/>
            </g>
            <!-- Inner depth edges (dashed) -->
            <g stroke="#1a5faa" stroke-width="8" stroke-dasharray="18 12" opacity="0.45">
              <line x1="170" y1="148" x2="50"  y2="270"/>
              <line x1="170" y1="148" x2="290" y2="270"/>
              <line x1="170" y1="148" x2="170" y2="220"/>
            </g>
            <!-- Nodes -->
            <circle cx="170" cy="30"  r="14" fill="#1a5faa"/>
            <circle cx="50"  cy="270" r="10" fill="#1a5faa" opacity="0.7"/>
            <circle cx="290" cy="270" r="10" fill="#1a5faa" opacity="0.7"/>
            <circle cx="170" cy="220" r="10" fill="#1a5faa" opacity="0.7"/>
          </svg>3<span>SE</span>
      </a>
      {render_version_switcher()}
    </div>
    <nav>
      <a href="{SITE_ROOT}/">Index</a>
      <a href="{SITE_ROOT}/shapes/">Shapes</a>
      <a href="{SITE_ROOT}/domains/">Domains</a>
      <a href="{SITE_ROOT}/terms/">Terms</a>
      <a href="{SITE_ROOT}/references/">References</a>
      <a href="{SITE_ROOT}/properties/">Properties</a>
    </nav>
  </div>
</header>
<main>
{version_banner}
{body}
</main>
<footer>
  <p>
    © 2022 3SE — System, Safety &amp; Security Engineering &nbsp;·&nbsp;
    <a href="https://www.3se.info/">www.3se.info</a> &nbsp;·&nbsp;
    Generated {now}
  </p>
</footer>
</body>
</html>"""


# ---------------------------------------------------------------------------
# Index page — searchable table
# ---------------------------------------------------------------------------

def render_index(se3_terms: list[dict], other_terms: list[dict],
                 references: list[dict],
                 se3_properties: list[dict], other_properties: list[dict],
                 domains: list[dict] | None = None) -> str:
    domains = domains or []
    all_entries: list[dict] = []
    for d in domains:
        all_entries.append({
            "title": d.get("title", ""),
            "type": "3SE Domain",
            "status": d.get("status", ""),
            "stem": d["_stem"],
            "dir": "domains",
            "desc": d.get("description", ""),
        })
    for t in se3_terms:
        all_entries.append({
            "title": t.get("title", ""),
            "type": "3SE Term",
            "status": t.get("status", ""),
            "stem": t["_stem"],
            "dir": "terms",
            "desc": t.get("description", ""),
        })
    for t in other_terms:
        all_entries.append({
            "title": t.get("title", ""),
            "type": "Term",
            "status": t.get("status", ""),
            "stem": t["_stem"],
            "dir": "terms",
            "desc": t.get("description", ""),
        })
    for r in references:
        raw_status, _, _ = resolve_status(r)
        all_entries.append({
            "title": r.get("title", ""),
            "type": "Reference",
            "status": raw_status,
            "stem": r["_stem"],
            "dir": "references",
            "desc": r.get("abstract", ""),
        })
    for p in se3_properties:
        raw_status, _, _ = resolve_status(p)
        all_entries.append({
            "title": p.get("title", ""),
            "type": "3SE Property",
            "status": raw_status,
            "stem": p["_stem"],
            "dir": "properties",
            "desc": p.get("description", ""),
        })
    for p in other_properties:
        raw_status, _, _ = resolve_status(p)
        all_entries.append({
            "title": p.get("title", ""),
            "type": "Property",
            "status": raw_status,
            "stem": p["_stem"],
            "dir": "properties",
            "desc": p.get("description", ""),
        })

    rows = ""
    for e in all_entries:
        status_cell = ""
        if e["status"]:
            # Build a temporary dict to reuse resolve_status
            _tmp = {"status": e["status"], "bibo:status": e["status"]}
            _, s_label, s_color = resolve_status(_tmp)
            if s_label:
                status_cell = (
                    f'<span class="badge" style="color:{s_color};border-color:{s_color}">'
                    f'{s_label}</span>'
                )
        type_style = {
            "3SE Domain": "color:var(--accent);font-weight:500",
            "3SE Term": "color:var(--text);font-weight:500",
            "Term": "color:var(--text2)",
            "Reference": "color:var(--green)",
            "3SE Property": "color:var(--accent);font-weight:500",
            "Property": "color:var(--muted)",
        }.get(e["type"], "")
        desc = e["desc"][:100] + ("…" if len(e["desc"]) > 100 else "")
        safe_title = e["title"].replace('"', "&quot;")
        safe_desc = e["desc"].replace('"', "&quot;")
        safe_type = e["type"].lower()
        safe_status = e["status"].lower()
        rows += (
            f'<tr data-q="{safe_title.lower()} {safe_desc.lower()}"'
            f' data-type="{safe_type}" data-status="{safe_status}">'
            f'<td><a href="{SITE_ROOT}/{e["dir"]}/{e["stem"]}/">{e["title"]}</a></td>'
            f'<td><span style="font-family:var(--mono);font-size:.75rem;{type_style}">'
            f'{e["type"]}</span></td>'
            f'<td>{status_cell}</td>'
            f'<td class="desc">{desc}</td>'
            f'</tr>\n'
        )

    total = len(all_entries)
    body = f"""
<div style="margin-top:3rem; margin-bottom:3rem">
  <p class="section-label">
    The Ontology
  </p>
  <h1>3SE Ontology</h1>
  <p style="margin-top:.75rem;color:var(--muted);font-size:.95rem;max-width:560px">
    A formal, shared vocabulary that aligns concepts across system, safety,
    and security engineering.<br><br>
    {f'{len(domains)} 3SE domains &nbsp;·&nbsp;' if domains else ''}
    {len(se3_terms)} 3SE terms &nbsp;·&nbsp;
    {len(other_terms)} other terms &nbsp;·&nbsp;
    {f'{len(se3_properties)} 3SE properties &nbsp;·&nbsp;<br>' if se3_properties else ''}
    {f'{len(other_properties)} other properties &nbsp;·&nbsp;' if other_properties else ''}
    {len(references)} references.
  </p>
</div>

<div class="filter-bar">
  <input id="search" type="search" placeholder="Search by title or description…">
  <select id="filter-type">
    <option value="">All types</option>
    <option value="3se domain">3SE Domains</option>
    <option value="3se term">3SE Terms</option>
    <option value="term">Other Terms</option>
    <option value="3se property">3SE Properties</option>
    <option value="property">Other Properties</option>
    <option value="reference">References</option>
  </select>
  <select id="filter-status">
    <option value="">All statuses</option>
    <optgroup label="Term & Property statuses">
      <option value="draft">Draft</option>
      <option value="reviewed">Under Review</option>
      <option value="reviewed">Reviewed</option>
      <option value="approved">Approved</option>
      <option value="reviewed">Under Approval</option>
      <option value="standard">Standard</option>
    </optgroup>
    <optgroup label="Reference statuses">
      <option value="bibo:draft">Draft (bibo)</option>
      <option value="bibo:published">Published</option>
      <option value="bibo:peerReviewed">Peer Reviewed</option>
      <option value="bibo:forthcoming">Forthcoming</option>
      <option value="bibo:unpublished">Unpublished</option>
    </optgroup>
  </select>
  <span id="count" style="font-family:var(--mono);font-size:.75rem;
        color:var(--muted);white-space:nowrap">{total} entries</span>
</div>

<table class="index-table" id="main-table">
  <thead>
    <tr>
      <th>Title</th>
      <th>Type</th>
      <th>Status</th>
      <th>Description</th>
    </tr>
  </thead>
  <tbody id="tbody">{rows}</tbody>
</table>
<p id="empty" style="display:none;padding:3rem;text-align:center;
   color:var(--muted);font-family:var(--mono);font-size:.85rem">
  No entries match your search.
</p>

<script>
const rows   = Array.from(document.querySelectorAll('#tbody tr'));
const search = document.getElementById('search');
const fType  = document.getElementById('filter-type');
const fStat  = document.getElementById('filter-status');
const count  = document.getElementById('count');
const empty  = document.getElementById('empty');
const table  = document.getElementById('main-table');

function filter() {{
  const q = search.value.toLowerCase().trim();
  const t = fType.value;
  const s = fStat.value;
  let n = 0;
  rows.forEach(r => {{
    const show = (!q || r.dataset.q.includes(q))
              && (!t || r.dataset.type === t)
              && (!s || r.dataset.status === s);
    r.style.display = show ? '' : 'none';
    if (show) n++;
  }});
  count.textContent = n + (n === 1 ? ' entry' : ' entries');
  empty.style.display = n === 0 ? 'block' : 'none';
  table.style.display  = n === 0 ? 'none'  : '';
}}

search.addEventListener('input', filter);
fType.addEventListener('change', filter);
fStat.addEventListener('change', filter);
</script>
"""
    return html_shell("Index", body,
                      description="3SE Ontology — formal vocabulary for system, safety and security engineering.")


# ---------------------------------------------------------------------------
# Term page
# ---------------------------------------------------------------------------

def render_uri_link(uri: str, label: str | None = None) -> str:
    display = label or stem_from_uri(uri)
    href = href_for_uri(uri)
    if is_internal_uri(uri):
        return f'<a href="{href}">{display}</a>'
    return f'<a href="{uri}" target="_blank" rel="noopener">{display} ↗</a>'


BREAKDOWN_STEM_RE = re.compile(r"^(.+?)-breakdown-structure-3se(?:-[0-9a-f]{16})?$")


def is_breakdown_structure(term: dict) -> str | None:
    """
    Return the decomposed concept name if this term is a breakdown structure,
    or None otherwise. Detection is based on the @id stem.
    e.g. ".../system-breakdown-structure-3se-<UUID>" -> "System"
    """
    term_id = term.get("@id", "")
    stem = term_id.rstrip("/").rsplit("/", 1)[-1]
    m = BREAKDOWN_STEM_RE.match(stem)
    if m:
        return m.group(1).replace("-", " ").title()
    return None


def render_breakdown_diagram(term: dict, terms_index: dict,
                             represents_index: dict | None = None) -> str:
    """
    Render a breakdown structure diagram as a Mermaid flowchart.

    Traverses the breakdown structure's 'related' list, collects
    isComposedOf / isRepresentedBy / allocates / canBe from each related term, and
    also adds the computed inverse 'represents' relation (derived from other terms'
    isRepresentedBy fields via represents_index).

    Emits a Mermaid flowchart TD definition.
    """
    if not is_breakdown_structure(term):
        return ""

    related_uris = term.get("related", [])
    if isinstance(related_uris, str):
        related_uris = [related_uris]
    if not related_uris:
        return ""

    node_ids: dict[str, str] = {}
    node_labels: dict[str, str] = {}
    counter = [0]

    def node_id(uri: str) -> str:
        if uri not in node_ids:
            counter[0] += 1
            node_ids[uri] = f"N{counter[0]}"
        return node_ids[uri]

    def label_for(uri: str) -> str:
        if uri in node_labels:
            return node_labels[uri]
        entry = terms_index.get(uri)
        if entry:
            title = entry.get("title", "")
            lbl = title.split(" - ", 1)[0].strip() if " - " in title else title
        else:
            stem = uri.rstrip("/").rsplit("/", 1)[-1]
            stem = re.sub(r"-[0-9a-f]{16}$", "", stem)
            stem = re.sub(r"-3se$", "", stem)
            lbl = stem.replace("-", " ").title()
        node_labels[uri] = lbl
        return lbl

    edges = []  # (subj_uri, rel, obj_uri)

    for rel_uri in related_uris:
        rel_term = terms_index.get(rel_uri)
        if rel_term is None:
            continue
        # Do NOT pre-register rel_uri as a node — only register it if it
        # actually has structural relations (i.e. appears in at least one edge)
        for obj_uri in (rel_term.get("isComposedOf") or []):
            node_id(rel_uri)
            label_for(rel_uri)
            node_id(obj_uri)
            label_for(obj_uri)
            edges.append((rel_uri, "composition", obj_uri))
        for obj_uri in (rel_term.get("isRepresentedBy") or []):
            node_id(rel_uri)
            label_for(rel_uri)
            node_id(obj_uri)
            label_for(obj_uri)
            edges.append((rel_uri, "representation", obj_uri))
        for obj_uri in (rel_term.get("allocates") or []):
            node_id(rel_uri)
            label_for(rel_uri)
            node_id(obj_uri)
            label_for(obj_uri)
            edges.append((rel_uri, "allocation", obj_uri))
        for obj_uri in (rel_term.get("canBe") or []):
            node_id(rel_uri)
            label_for(rel_uri)
            node_id(obj_uri)
            label_for(obj_uri)
            edges.append((rel_uri, "recursion", obj_uri))
        # represents: inverse of isRepresentedBy — other terms that declare
        # isRepresentedBy pointing at rel_uri are "represented by" rel_uri,
        # so rel_uri "represents" those terms.
        if represents_index:
            for represented_term in (represents_index.get(rel_uri) or []):
                represented_uri = represented_term.get("@id", "")
                if represented_uri:
                    node_id(rel_uri)
                    label_for(rel_uri)
                    node_id(represented_uri)
                    label_for(represented_uri)
                    edges.append((represented_uri, "representation", rel_uri))

    # Secondary pass: run once after the primary pass so registered_uris is complete.
    # Candidates = related_uris union already-registered nodes, to cover:
    #   (a) terms in related with only subClassOf/exposes/allocates (e.g. system-feature)
    #   (b) target-only nodes that carry further relations (e.g. activity)
    registered_uris = set(node_ids.keys())
    related_set = set(related_uris)
    candidates = list(dict.fromkeys(list(related_uris) + list(registered_uris)))
    for child_uri in candidates:
        child_term = terms_index.get(child_uri)
        if child_term is None:
            continue
        subclass_of = child_term.get("subClassOf") or []
        if isinstance(subclass_of, str):
            subclass_of = [subclass_of]
        for parent_uri in subclass_of:
            if parent_uri in registered_uris:
                node_id(child_uri)
                label_for(child_uri)
                edges.append((child_uri, "subclassof", parent_uri))
        exposes = child_term.get("exposes") or []
        if isinstance(exposes, str):
            exposes = [exposes]
        for iface_uri in exposes:
            if iface_uri in registered_uris:
                node_id(child_uri)
                label_for(child_uri)
                edges.append((child_uri, "exposes", iface_uri))
        for obj_uri in (child_term.get("allocates") or []):
            if obj_uri in registered_uris or obj_uri in related_set:
                node_id(child_uri)
                label_for(child_uri)
                node_id(obj_uri)
                label_for(obj_uri)
                edges.append((child_uri, "allocation", obj_uri))

    if not edges:
        return ""

    # Deduplicate edges (same subject, relation, object may appear from multiple sources)
    edges = list(dict.fromkeys(edges))

    # Deduplicate nodes by label — if two URIs resolve to the same display label,
    # keep only the first one and remap all references to it
    label_to_primary_uri: dict[str, str] = {}  # lower(label) -> first URI seen
    uri_remap: dict[str, str] = {}  # duplicate URI -> primary URI

    for uri in list(node_ids.keys()):
        lbl_lower = node_labels.get(uri, "").lower()
        if lbl_lower in label_to_primary_uri:
            uri_remap[uri] = label_to_primary_uri[lbl_lower]
        else:
            label_to_primary_uri[lbl_lower] = uri

    # Apply remap to edges
    if uri_remap:
        edges = [
            (uri_remap.get(s, s), rel, uri_remap.get(o, o))
            for s, rel, o in edges
        ]
        edges = list(dict.fromkeys(edges))  # deduplicate again after remap
        # Remove remapped URIs from node_ids
        for uri in uri_remap:
            node_ids.pop(uri, None)
            node_labels.pop(uri, None)

    lines = ["flowchart TD"]
    for uri, nid in node_ids.items():
        lbl = node_labels.get(uri, nid).replace('"', "'")
        lines.append(f'    {nid}["{lbl}"]')
    lines.append("")
    for subj_uri, rel, obj_uri in edges:
        s, o = node_id(subj_uri), node_id(obj_uri)
        if rel == "composition":
            lines.append(f"    {s} -->|composed of| {o}")
        elif rel == "representation":
            lines.append(f"    {s} -.->|represented by| {o}")
        elif rel == "allocation":
            lines.append(f"    {s} -.->|allocates| {o}")
        elif rel == "subclassof":
            lines.append(f"    {s} -->|subclass of| {o}")
        elif rel == "exposes":
            lines.append(f"    {s} -.->|exposes| {o}")
        else:
            lines.append(f"    {s} -.->|can be| {o}")

    mermaid_src = "\n".join(lines)
    return (
        '<div class="card" style="margin-top:1.5rem">'
        '<h3 style="margin-bottom:1rem">Structure</h3>'
        f'<div class="mermaid">{mermaid_src}</div>'
        '</div>'
    )


ANALYSIS_BASE_URI = "https://www.3se.info/3se-onto/terms/analysis-3se-069b5a9129c37ebe"
ROLE_BASE_URI = "https://www.3se.info/3se-onto/terms/role-3se-069c451bef157773"
BREAKDOWN_BASE_URI = "https://www.3se.info/3se-onto/terms/breakdown-structure-3se-069d166fa9037b67"
CONCEPTUAL_MODEL_BASE_URI = "https://www.3se.info/3se-onto/terms/conceptual-model-3se-069d3d5560bf7635"


def is_analysis_subclass(term: dict) -> bool:
    """Return True if this term declares subClassOf analysis-3se-069b5a9129c37ebe."""
    subclass = term.get("subClassOf")
    if not subclass:
        return False
    uris = [subclass] if isinstance(subclass, str) else subclass
    return ANALYSIS_BASE_URI in uris


def render_analysis_allocates_diagram(
        term: dict,
        terms_index: dict) -> str:
    """
    Render a Mermaid flowchart showing the allocates relation of the elements
    related to an analysis term (any subclass of analysis-3se).

    For each URI in the term's 'related' list, look up the term in terms_index
    and collect its 'allocates' targets. Emit one node per subject and one node
    per allocated target, connected by a labelled dashed arrow.

    Only rendered when the term is a direct subclass of analysis-3se.
    Returns an empty string when there is nothing to show.
    """
    if not is_analysis_subclass(term):
        return ""

    related_uris = term.get("related", [])
    if isinstance(related_uris, str):
        related_uris = [related_uris]
    if not related_uris:
        return ""

    # -- Node registry (mirrors render_breakdown_diagram) --------------------
    node_ids: dict[str, str] = {}
    node_labels: dict[str, str] = {}
    counter = [0]

    def node_id(uri: str) -> str:
        if uri not in node_ids:
            counter[0] += 1
            node_ids[uri] = f"N{counter[0]}"
        return node_ids[uri]

    def label_for(uri: str) -> str:
        if uri in node_labels:
            return node_labels[uri]
        entry = terms_index.get(uri)
        if entry:
            title = entry.get("title", "")
            lbl = title.split(" - ", 1)[0].strip() if " - " in title else title
        else:
            stem = uri.rstrip("/").rsplit("/", 1)[-1]
            stem = re.sub(r"-[0-9a-f]{16}$", "", stem)
            stem = re.sub(r"-3se$", "", stem)
            lbl = stem.replace("-", " ").title()
        node_labels[uri] = lbl
        return lbl

    allocates_edges = []  # (subj_uri, obj_uri)

    for rel_uri in related_uris:
        rel_term = terms_index.get(rel_uri)
        if rel_term is None:
            continue
        allocates = rel_term.get("allocates") or []
        if isinstance(allocates, str):
            allocates = [allocates]
        for obj_uri in allocates:
            node_id(rel_uri)
            label_for(rel_uri)
            node_id(obj_uri)
            label_for(obj_uri)
            allocates_edges.append((rel_uri, obj_uri))

    if not allocates_edges:
        return ""

    # Second pass: for every URI in related_uris union the first-pass nodes,
    # follow its subClassOf relation and emit a subclass-of edge to its parent.
    # A parent is registered when it is already a first-pass node OR when it
    # has an allocates relation pointing to a first-pass node — this surfaces
    # superclass terms (e.g. attribute) that allocate a related term (e.g. goal).
    subclassof_edges = []  # (child_uri, parent_uri)
    allocates_nodes = set(node_ids.keys())  # all nodes from the first pass
    second_pass_candidates = list(dict.fromkeys(list(related_uris) + list(allocates_nodes)))
    for child_uri in second_pass_candidates:
        child_term = terms_index.get(child_uri)
        if child_term is None:
            continue
        subclass_of = child_term.get("subClassOf") or []
        if isinstance(subclass_of, str):
            subclass_of = [subclass_of]
        for parent_uri in subclass_of:
            already_registered = parent_uri in allocates_nodes
            if not already_registered:
                parent_term = terms_index.get(parent_uri)
                if parent_term is None:
                    continue
                p_alloc = parent_term.get("allocates") or []
                if isinstance(p_alloc, str):
                    p_alloc = [p_alloc]
                if not any(t in allocates_nodes for t in p_alloc):
                    continue
            node_id(child_uri)
            label_for(child_uri)
            node_id(parent_uri)
            label_for(parent_uri)
            subclassof_edges.append((child_uri, parent_uri))

    # Third pass: for each node registered so far, follow its allocates relation
    # and collect edges — but only to targets already registered, to avoid pulling
    # in unrelated terms reachable via the newly registered superclass nodes.
    registered_before_third = set(node_ids.keys())
    for parent_uri in list(registered_before_third):
        parent_term = terms_index.get(parent_uri)
        if parent_term is None:
            continue
        parent_allocates = parent_term.get("allocates") or []
        if isinstance(parent_allocates, str):
            parent_allocates = [parent_allocates]
        for obj_uri in parent_allocates:
            if obj_uri not in registered_before_third:
                continue
            node_id(parent_uri)
            label_for(parent_uri)
            allocates_edges.append((parent_uri, obj_uri))

    # Deduplicate
    allocates_edges = list(dict.fromkeys(allocates_edges))
    subclassof_edges = list(dict.fromkeys(subclassof_edges))

    # Deduplicate nodes by label (same logic as render_breakdown_diagram)
    label_to_primary_uri: dict[str, str] = {}
    uri_remap: dict[str, str] = {}

    for uri in list(node_ids.keys()):
        lbl_lower = node_labels.get(uri, "").lower()
        if lbl_lower in label_to_primary_uri:
            uri_remap[uri] = label_to_primary_uri[lbl_lower]
        else:
            label_to_primary_uri[lbl_lower] = uri

    if uri_remap:
        allocates_edges = [
            (uri_remap.get(s, s), uri_remap.get(o, o))
            for s, o in allocates_edges
        ]
        allocates_edges = list(dict.fromkeys(allocates_edges))
        subclassof_edges = [
            (uri_remap.get(s, s), uri_remap.get(o, o))
            for s, o in subclassof_edges
        ]
        subclassof_edges = list(dict.fromkeys(subclassof_edges))
        for uri in uri_remap:
            node_ids.pop(uri, None)
            node_labels.pop(uri, None)

    lines = ["flowchart TD"]
    for uri, nid in node_ids.items():
        lbl = node_labels.get(uri, nid).replace('"', "'")
        lines.append(f'    {nid}["{lbl}"]')
    lines.append("")
    for subj_uri, obj_uri in allocates_edges:
        s = node_id(subj_uri)
        o = node_id(obj_uri)
        lines.append(f"    {s} -.->|allocates| {o}")
    for child_uri, parent_uri in subclassof_edges:
        c = node_id(child_uri)
        p = node_id(parent_uri)
        lines.append(f"    {c} -->|subclass of| {p}")

    mermaid_src = "\n".join(lines)
    return (
        '<div class="card" style="margin-top:1.5rem">'
        '<h3 style="margin-bottom:1rem">Allocations</h3>'
        f'<div class="mermaid">{mermaid_src}</div>'
        '</div>'
    )


def render_variability_diagram(term: dict, terms_index: dict) -> str:
    """
    Render a Mermaid flowchart for variant terms showing the full variability chain.

    Triggered only when the term has an 'isVariantOf' field.
    The diagram follows:
      - isVariantOf edges: variant → base concept
      - allocates edges: variant → allocated concepts (recursively)
      - For each allocated concept, its isVariantOf edge (if any)
    """
    if not term.get("isVariantOf"):
        return ""

    node_ids: dict[str, str] = {}
    node_labels: dict[str, str] = {}
    counter = [0]

    def node_id(uri: str) -> str:
        if uri not in node_ids:
            counter[0] += 1
            node_ids[uri] = f"N{counter[0]}"
        return node_ids[uri]

    def label_for(uri: str) -> str:
        if uri in node_labels:
            return node_labels[uri]
        entry = terms_index.get(uri)
        if entry:
            title = entry.get("title", "")
            lbl = title.split(" - ", 1)[0].strip() if " - " in title else title
        else:
            stem = uri.rstrip("/").rsplit("/", 1)[-1]
            stem = re.sub(r"-[0-9a-f]{16}$", "", stem)
            stem = re.sub(r"-3se$", "", stem)
            lbl = stem.replace("-", " ").title()
        node_labels[uri] = lbl
        return lbl

    isvariantof_edges: list[tuple[str, str]] = []
    allocates_edges: list[tuple[str, str]] = []
    visited: set[str] = set()

    def collect(term_data: dict) -> None:
        uri = term_data.get("@id", "")
        if not uri or uri in visited:
            return
        visited.add(uri)

        variant_of = term_data.get("isVariantOf", [])
        if isinstance(variant_of, str):
            variant_of = [variant_of]
        for base_uri in variant_of:
            node_id(uri); label_for(uri)
            node_id(base_uri); label_for(base_uri)
            isvariantof_edges.append((uri, base_uri))

        allocates = term_data.get("allocates", [])
        if isinstance(allocates, str):
            allocates = [allocates]
        for alloc_uri in allocates:
            node_id(uri); label_for(uri)
            node_id(alloc_uri); label_for(alloc_uri)
            allocates_edges.append((uri, alloc_uri))
            alloc_term = terms_index.get(alloc_uri)
            if alloc_term:
                collect(alloc_term)

    collect(term)

    all_edges = isvariantof_edges + allocates_edges
    if not all_edges:
        return ""

    isvariantof_edges = list(dict.fromkeys(isvariantof_edges))
    allocates_edges = list(dict.fromkeys(allocates_edges))

    lines = ["graph TD"]
    for uri, nid in node_ids.items():
        lbl = label_for(uri).replace('"', "'")
        lines.append(f'    {nid}["{lbl}"]')
    lines.append("")
    for subj_uri, obj_uri in isvariantof_edges:
        s, o = node_id(subj_uri), node_id(obj_uri)
        lines.append(f"    {s} -.->|variant of| {o}")
    for subj_uri, obj_uri in allocates_edges:
        s, o = node_id(subj_uri), node_id(obj_uri)
        lines.append(f"    {s} -.->|allocates| {o}")

    mermaid_src = "\n".join(lines)
    return (
        '<div class="card" style="margin-top:1.5rem">'
        '<h3 style="margin-bottom:1rem">Variability</h3>'
        f'<div class="mermaid">{mermaid_src}</div>'
        '</div>'
    )


def render_classification_diagram(
        term: dict,
        superclass_index: dict[str, list[dict]],
        terms_index: dict) -> str:
    """
    Render a Mermaid flowchart showing the full subclass/superclass hierarchy of
    the considered term. Traverses recursively upward (via subClassOf) and
    downward (via superclass_index). Only subclass-of edges are shown.

    Rendered for any term that has at least one subClassOf parent OR at least
    one direct subclass. Returns an empty string otherwise.
    """
    term_uri = term.get("@id", "")
    if not term_uri:
        return ""

    parents = term.get("subClassOf", [])
    if isinstance(parents, str):
        parents = [parents]
    if not parents and not superclass_index.get(term_uri):
        return ""

    node_ids: dict[str, str] = {}
    node_labels: dict[str, str] = {}
    counter = [0]

    def node_id(uri: str) -> str:
        if uri not in node_ids:
            counter[0] += 1
            node_ids[uri] = f"N{counter[0]}"
        return node_ids[uri]

    def label_for(uri: str) -> str:
        if uri in node_labels:
            return node_labels[uri]
        entry = terms_index.get(uri)
        if entry:
            title = entry.get("title", "")
            lbl = title.split(" - ", 1)[0].strip() if " - " in title else title
        else:
            stem = uri.rstrip("/").rsplit("/", 1)[-1]
            stem = re.sub(r"-[0-9a-f]{16}$", "", stem)
            stem = re.sub(r"-3se$", "", stem)
            lbl = stem.replace("-", " ").title()
        node_labels[uri] = lbl
        return lbl

    edges: list[tuple[str, str]] = []  # (child_uri, parent_uri)
    visited_up: set[str] = set()
    visited_down: set[str] = set()

    def collect_up(uri: str) -> None:
        if uri in visited_up:
            return
        visited_up.add(uri)
        data = terms_index.get(uri) or (term if uri == term_uri else {})
        up_parents = data.get("subClassOf", [])
        if isinstance(up_parents, str):
            up_parents = [up_parents]
        for parent_uri in up_parents:
            node_id(uri)
            label_for(uri)
            node_id(parent_uri)
            label_for(parent_uri)
            edges.append((uri, parent_uri))
            collect_up(parent_uri)

    def collect_down(uri: str) -> None:
        if uri in visited_down:
            return
        visited_down.add(uri)
        for child_term in sorted(superclass_index.get(uri, []),
                                 key=lambda t: t.get("title", "")):
            child_uri = child_term.get("@id", "")
            if not child_uri:
                continue
            node_id(child_uri)
            label_for(child_uri)
            node_id(uri)
            label_for(uri)
            edges.append((child_uri, uri))
            collect_down(child_uri)

    node_id(term_uri)
    label_for(term_uri)
    collect_up(term_uri)
    collect_down(term_uri)

    if not edges:
        return ""

    edges = list(dict.fromkeys(edges))

    lines = ["flowchart TD"]
    for uri, nid in node_ids.items():
        lbl = node_labels.get(uri, nid).replace('"', "\'")
        if uri == term_uri:
            lines.append(f'    {nid}["{lbl}"]:::current')
        else:
            lines.append(f'    {nid}["{lbl}"]')
    lines.append("")
    for child_uri, parent_uri in edges:
        c, p = node_id(child_uri), node_id(parent_uri)
        lines.append(f"    {c} -->|subclass of| {p}")
    lines.append("    classDef current fill:#e8f4f8,stroke:#2980b9,stroke-width:2px")

    mermaid_src = "\n".join(lines)
    return (
        '<div class="card" style="margin-top:1.5rem">'
        '<h3 style="margin-bottom:1rem">Classification</h3>'
        f'<div class="mermaid">{mermaid_src}</div>'
        '</div>'
    )


def render_term_allocates_diagram(
        term: dict,
        terms_index: dict,
        allocated_by_index: dict[str, list[dict]] | None = None) -> str:
    """
    Render a Mermaid flowchart showing the full allocates chain of the considered
    term, traversing recursively:

    - Downward: term -.->|allocates| target, then target's own allocates, etc.
    - Upward:   allocator -.->|allocates| term (via allocated_by_index), then
                each allocator's own allocators, etc.

    Rendered for any term that carries at least one direct allocates or allocated-by
    relation. Suppressed for analysis subclasses (they use the analysis allocates
    diagram instead). Returns an empty string otherwise.
    """
    term_uri = term.get("@id", "")
    if not term_uri:
        return ""

    allocates_direct = term.get("allocates", [])
    if isinstance(allocates_direct, str):
        allocates_direct = [allocates_direct]
    allocated_by_direct = (allocated_by_index or {}).get(term_uri, [])

    if not allocates_direct and not allocated_by_direct:
        return ""

    node_ids: dict[str, str] = {}
    node_labels: dict[str, str] = {}
    counter = [0]

    def node_id(uri: str) -> str:
        if uri not in node_ids:
            counter[0] += 1
            node_ids[uri] = f"N{counter[0]}"
        return node_ids[uri]

    def label_for(uri: str) -> str:
        if uri in node_labels:
            return node_labels[uri]
        entry = terms_index.get(uri)
        if entry:
            title = entry.get("title", "")
            lbl = title.split(" - ", 1)[0].strip() if " - " in title else title
        else:
            import re as _re
            stem = uri.rstrip("/").rsplit("/", 1)[-1]
            stem = _re.sub(r"-[0-9a-f]{16}$", "", stem)
            stem = _re.sub(r"-3se$", "", stem)
            lbl = stem.replace("-", " ").title()
        node_labels[uri] = lbl
        return lbl

    edges: list[tuple[str, str]] = []  # (allocator_uri, allocated_uri)
    visited_down: set[str] = set()
    visited_up: set[str] = set()

    def collect_down(uri: str) -> None:
        if uri in visited_down:
            return
        visited_down.add(uri)
        data = terms_index.get(uri) or (term if uri == term_uri else {})
        targets = data.get("allocates", [])
        if isinstance(targets, str):
            targets = [targets]
        for obj_uri in targets:
            node_id(uri)
            label_for(uri)
            node_id(obj_uri)
            label_for(obj_uri)
            edges.append((uri, obj_uri))
            collect_down(obj_uri)

    def collect_up(uri: str) -> None:
        if uri in visited_up:
            return
        visited_up.add(uri)
        for alloc_term in (allocated_by_index or {}).get(uri, []):
            alloc_uri = alloc_term.get("@id", "")
            if not alloc_uri:
                continue
            node_id(alloc_uri)
            label_for(alloc_uri)
            node_id(uri)
            label_for(uri)
            edges.append((alloc_uri, uri))
            collect_up(alloc_uri)

    node_id(term_uri)
    label_for(term_uri)
    collect_down(term_uri)
    collect_up(term_uri)

    if not edges:
        return ""

    edges = list(dict.fromkeys(edges))

    lines = ["flowchart TD"]
    for uri, nid in node_ids.items():
        lbl = node_labels.get(uri, nid).replace('"', "'")
        if uri == term_uri:
            lines.append(f'    {nid}["{lbl}"]:::current')
        else:
            lines.append(f'    {nid}["{lbl}"]')
    lines.append("")
    for alloc_uri, obj_uri in edges:
        a, o = node_id(alloc_uri), node_id(obj_uri)
        lines.append(f"    {a} -.->|allocates| {o}")
    lines.append("    classDef current fill:#e8f4f8,stroke:#2980b9,stroke-width:2px")

    mermaid_src = "\n".join(lines)
    return (
        '<div class="card" style="margin-top:1.5rem">'
        '<h3 style="margin-bottom:1rem">Allocations</h3>'
        f'<div class="mermaid">{mermaid_src}</div>'
        '</div>'
    )
def render_architecture_diagram(term: dict, terms_index: dict) -> str:
    """
    Render a Mermaid flowchart for terms whose title contains 'architecture'
    (case-insensitive, e.g. 'Functional architecture', 'Physical architecture').

    For each URI in the term's 'related' list, look up the related term and
    collect three kinds of structural relations it carries:

    - 'exposes': source element exposes an interface
          related_term -.->|exposes| interface_target
    - 'allocates': source element allocates a target (direct, or via interface)
          related_term -.->|allocates| target
    - 'isComposedOf': source element is composed of a component
          related_term -->|composed of| component

    The architecture term itself is NOT included as a node — the diagram shows
    the elements related to this architecture and their structural relations.

    Only rendered when at least one related term carries one of these fields.
    Returns an empty string otherwise.
    """
    title = term.get("title", "")
    if "architecture" not in title.lower():
        return ""

    term_uri = term.get("@id", "")
    if not term_uri:
        return ""

    related_uris = term.get("related", [])
    if isinstance(related_uris, str):
        related_uris = [related_uris]
    if not related_uris:
        return ""

    # ── Node registry (mirrors existing diagram helpers) ──────────────────
    node_ids: dict[str, str] = {}
    node_labels: dict[str, str] = {}
    counter = [0]

    def node_id(uri: str) -> str:
        if uri not in node_ids:
            counter[0] += 1
            node_ids[uri] = f"N{counter[0]}"
        return node_ids[uri]

    def label_for(uri: str) -> str:
        if uri in node_labels:
            return node_labels[uri]
        entry = terms_index.get(uri)
        if entry:
            t = entry.get("title", "")
            lbl = t.split(" - ", 1)[0].strip() if " - " in t else t
        else:
            stem = uri.rstrip("/").rsplit("/", 1)[-1]
            stem = re.sub(r"-[0-9a-f]{16}$", "", stem)
            stem = re.sub(r"-3se$", "", stem)
            lbl = stem.replace("-", " ").title()
        node_labels[uri] = lbl
        return lbl

    exposes_edges = []  # (source_uri, interface_uri)
    allocates_edges = []  # (source_uri, allocated_uri)
    composed_edges = []  # (source_uri, component_uri)

    # ── Scan related terms for exposes, allocates, and isComposedOf ───────
    for rel_uri in related_uris:
        rel_term = terms_index.get(rel_uri)
        if rel_term is None:
            continue

        # exposes: related_term -.->|exposes| interface
        exposes = rel_term.get("exposes") or []
        if isinstance(exposes, str):
            exposes = [exposes]
        for interface_uri in exposes:
            node_id(rel_uri)
            label_for(rel_uri)
            node_id(interface_uri)
            label_for(interface_uri)
            exposes_edges.append((rel_uri, interface_uri))

            # allocates from the interface term: interface -.->|allocates| target
            iface_term = terms_index.get(interface_uri)
            if iface_term:
                iface_allocates = iface_term.get("allocates") or []
                if isinstance(iface_allocates, str):
                    iface_allocates = [iface_allocates]
                for alloc_uri in iface_allocates:
                    node_id(interface_uri)
                    label_for(interface_uri)
                    node_id(alloc_uri)
                    label_for(alloc_uri)
                    allocates_edges.append((interface_uri, alloc_uri))

        # allocates: related_term -.->|allocates| target
        allocates = rel_term.get("allocates") or []
        if isinstance(allocates, str):
            allocates = [allocates]
        for alloc_uri in allocates:
            node_id(rel_uri)
            label_for(rel_uri)
            node_id(alloc_uri)
            label_for(alloc_uri)
            allocates_edges.append((rel_uri, alloc_uri))

        # isComposedOf: related_term -->|composed of| component
        composed = rel_term.get("isComposedOf") or []
        if isinstance(composed, str):
            composed = [composed]
        for comp_uri in composed:
            node_id(rel_uri)
            label_for(rel_uri)
            node_id(comp_uri)
            label_for(comp_uri)
            composed_edges.append((rel_uri, comp_uri))

    if not exposes_edges and not allocates_edges and not composed_edges:
        return ""

    # Deduplicate
    exposes_edges = list(dict.fromkeys(exposes_edges))
    allocates_edges = list(dict.fromkeys(allocates_edges))
    composed_edges = list(dict.fromkeys(composed_edges))

    # Deduplicate nodes by label (same logic as existing diagram functions)
    label_to_primary_uri: dict[str, str] = {}
    uri_remap: dict[str, str] = {}

    for uri in list(node_ids.keys()):
        lbl_lower = node_labels.get(uri, "").lower()
        if lbl_lower in label_to_primary_uri:
            uri_remap[uri] = label_to_primary_uri[lbl_lower]
        else:
            label_to_primary_uri[lbl_lower] = uri

    if uri_remap:
        exposes_edges = [
            (uri_remap.get(s, s), uri_remap.get(o, o))
            for s, o in exposes_edges
        ]
        allocates_edges = [
            (uri_remap.get(s, s), uri_remap.get(o, o))
            for s, o in allocates_edges
        ]
        composed_edges = [
            (uri_remap.get(s, s), uri_remap.get(o, o))
            for s, o in composed_edges
        ]
        exposes_edges = list(dict.fromkeys(exposes_edges))
        allocates_edges = list(dict.fromkeys(allocates_edges))
        composed_edges = list(dict.fromkeys(composed_edges))
        for uri in uri_remap:
            node_ids.pop(uri, None)
            node_labels.pop(uri, None)

    lines = ["flowchart TD"]
    for uri, nid in node_ids.items():
        lbl = node_labels.get(uri, nid).replace('"', "'")
        lines.append(f'    {nid}["{lbl}"]')
    lines.append("")
    for src_uri, comp_uri in composed_edges:
        s, c = node_id(src_uri), node_id(comp_uri)
        lines.append(f"    {s} -->|composed of| {c}")
    for src_uri, iface_uri in exposes_edges:
        s, i = node_id(src_uri), node_id(iface_uri)
        lines.append(f"    {s} -.->|exposes| {i}")
    for src_uri, alloc_uri in allocates_edges:
        s, a = node_id(src_uri), node_id(alloc_uri)
        lines.append(f"    {s} -.->|allocates| {a}")

    mermaid_src = "\n".join(lines)
    return (
        '<div class="card" style="margin-top:1.5rem">'
        '<h3 style="margin-bottom:1rem">Architecture</h3>'
        f'<div class="mermaid">{mermaid_src}</div>'
        '</div>'
    )


def render_role_analysis_matrix(
        term: dict,
        superclass_index: dict[str, list[dict]]
) -> str:
    """
    Render a responsibility matrix on four pages:

    Role - 3SE
        rows  = child roles   (subclasses of role-3se)
        cols  = child analyses (subclasses of analysis-3se)
               + child breakdown structures (subclasses of breakdown-structure-3se)
               + child conceptual models   (subclasses of conceptual-model-3se)
               with a column-group separator between each set

    Analysis - 3SE
        rows  = child analyses (subclasses of analysis-3se)
        cols  = child roles    (subclasses of role-3se)

    Breakdown structure - 3SE
        rows  = child breakdown structures (subclasses of breakdown-structure-3se)
        cols  = child roles                (subclasses of role-3se)

    Conceptual model - 3SE
        rows  = child conceptual models (subclasses of conceptual-model-3se)
        cols  = child roles             (subclasses of role-3se)

    Cell values are drawn from the role's isResponsibleFor / isAccountableFor /
    isSupporting fields.

    Cell values:
      R  — isResponsibleFor
      A  — isAccountableFor
      S  — isSupporting
      —  — no relation
    """
    term_id = term.get("@id", "")
    title = term.get("title", "")

    is_role_page = title.startswith("Role - 3SE")
    is_analysis_page = title.startswith("Analysis - 3SE")
    is_breakdown_page = title.startswith("Breakdown structure - 3SE")
    is_model_page = title.startswith("Conceptual model - 3SE")

    if not (is_role_page or is_analysis_page or is_breakdown_page or is_model_page):
        return ""

    # ── Collect child roles ──────────────────────────────────────────────
    if is_role_page:
        child_roles = superclass_index.get(term_id, [])
    else:
        child_roles = superclass_index.get(ROLE_BASE_URI, [])

    if not child_roles:
        return ""
    child_roles = sorted(child_roles, key=lambda t: t.get("title", ""))

    # ── Collect child analyses ───────────────────────────────────────────
    if is_analysis_page:
        child_analyses = superclass_index.get(term_id, [])
    else:
        child_analyses = superclass_index.get(ANALYSIS_BASE_URI, [])
    child_analyses = sorted(child_analyses or [], key=lambda t: t.get("title", ""))

    # ── Collect child breakdown structures ───────────────────────────────
    if is_breakdown_page:
        child_breakdowns = superclass_index.get(term_id, [])
    else:
        child_breakdowns = superclass_index.get(BREAKDOWN_BASE_URI, [])
    child_breakdowns = sorted(child_breakdowns or [], key=lambda t: t.get("title", ""))

    # ── Collect child conceptual models ──────────────────────────────────
    if is_model_page:
        child_models = superclass_index.get(term_id, [])
    else:
        child_models = superclass_index.get(CONCEPTUAL_MODEL_BASE_URI, [])
    child_models = sorted(child_models or [], key=lambda t: t.get("title", ""))

    # Guard: each page needs the columns it is responsible for
    if is_role_page and not child_analyses and not child_breakdowns and not child_models:
        return ""
    if is_analysis_page and not child_analyses:
        return ""
    if is_breakdown_page and not child_breakdowns:
        return ""
    if is_model_page and not child_models:
        return ""

    # ── Shared helpers ────────────────────────────────────────────────────
    def short_label(t: str) -> str:
        return t.split(" - ")[0].strip()

    def cell_html(val: str, first_in_group: bool = False) -> str:
        border = "border-left:2px solid var(--border2);" if first_in_group else ""
        if val == "R":
            return (
                f'<td style="text-align:center;padding:.4rem .5rem;{border}">'
                '<span style="font-family:var(--mono);font-size:.8rem;'
                'font-weight:700;color:var(--text)">R</span></td>'
            )
        if val == "A":
            return (
                f'<td style="text-align:center;padding:.4rem .5rem;{border}">'
                '<span style="font-family:var(--mono);font-size:.8rem;'
                'color:var(--text2)">A</span></td>'
            )
        if val == "S":
            return (
                f'<td style="text-align:center;padding:.4rem .5rem;{border}">'
                '<span style="font-family:var(--mono);font-size:.8rem;'
                'color:var(--muted)">S</span></td>'
            )
        return f'<td style="text-align:center;padding:.4rem .5rem;{border}color:var(--border2)">—</td>'

    def col_header(entry: dict) -> str:
        return (
            f'<th style="font-family:var(--mono);font-size:.65rem;font-weight:600;'
            f'color:var(--muted);letter-spacing:.06em;text-transform:uppercase;'
            f'padding:.4rem .5rem;white-space:nowrap;'
            f'writing-mode:vertical-rl;transform:rotate(180deg);min-width:2rem">'
            f'<a href="{href_for_uri(entry.get("@id", ""))}" '
            f'style="color:inherit;text-decoration:none">'
            f'{short_label(entry.get("title", ""))}</a></th>'
        )

    def group_header_th(label: str, span: int, first: bool = False) -> str:
        border = "border-left:2px solid var(--border2);" if not first else ""
        return (
            f'<th colspan="{span}" style="{border}font-family:var(--mono);'
            f'font-size:.6rem;font-weight:600;color:var(--accent);'
            f'letter-spacing:.1em;text-transform:uppercase;'
            f'padding:.2rem .5rem;text-align:center;'
            f'border-bottom:1px solid var(--border2)">{label}</th>'
        )

    # ── Build lookup: role_uri → {col_uri: "R"|"A"|"S"|""} ───────────────
    def build_role_matrix(col_uris: set[str]) -> dict[str, dict[str, str]]:
        matrix: dict[str, dict[str, str]] = {}
        for role in child_roles:
            role_uri = role.get("@id", "")
            row: dict[str, str] = {u: "" for u in col_uris}
            for u in role.get("isResponsibleFor", []):
                if u in col_uris:
                    row[u] = "R"
            for u in role.get("isAccountableFor", []):
                if u in col_uris:
                    row[u] = "A"
            for u in role.get("isSupporting", []):
                if u in col_uris:
                    row[u] = "S"
            matrix[role_uri] = row
        return matrix

    # ── Build lookup: row_uri → {role_uri: "R"|"A"|"S"|""} ──────────────
    # Used for Analysis, Breakdown structure and Conceptual model pages where
    # row items are looked up against each role's typed fields.
    def build_row_matrix(row_uris: list[str]) -> dict[str, dict[str, str]]:
        roles_uris = {r.get("@id", "") for r in child_roles}
        matrix: dict[str, dict[str, str]] = {}
        for row_uri in row_uris:
            row: dict[str, str] = {r_uri: "" for r_uri in roles_uris}
            for role in child_roles:
                role_id = role.get("@id", "")
                for u in role.get("isResponsibleFor", []):
                    if u == row_uri:
                        row[role_id] = "R"
                for u in role.get("isAccountableFor", []):
                    if u == row_uri:
                        row[role_id] = "A"
                for u in role.get("isSupporting", []):
                    if u == row_uri:
                        row[role_id] = "S"
            matrix[row_uri] = row
        return matrix

    # ── PAGE: Role - 3SE ─────────────────────────────────────────────────
    # rows = roles, cols = analyses | breakdown structures | conceptual models
    if is_role_page:
        analysis_uris = {a.get("@id", "") for a in child_analyses}
        breakdown_uris = {b.get("@id", "") for b in child_breakdowns}
        model_uris = {m.get("@id", "") for m in child_models}
        all_col_uris = analysis_uris | breakdown_uris | model_uris
        matrix = build_role_matrix(all_col_uris)

        table_rows = ""
        for role in child_roles:
            role_uri = role.get("@id", "")
            role_href = href_for_uri(role_uri)
            role_name = short_label(role.get("title", ""))
            row_data = matrix[role_uri]

            analysis_cells = "".join(
                cell_html(row_data.get(a.get("@id", ""), ""), first_in_group=(i == 0 and False))
                for i, a in enumerate(child_analyses)
            )
            breakdown_cells = "".join(
                cell_html(row_data.get(b.get("@id", ""), ""), first_in_group=(i == 0 and bool(child_analyses)))
                for i, b in enumerate(child_breakdowns)
            )
            model_cells = "".join(
                cell_html(row_data.get(m.get("@id", ""), ""),
                          first_in_group=(i == 0 and bool(child_analyses or child_breakdowns)))
                for i, m in enumerate(child_models)
            )

            table_rows += (
                f'<tr style="border-bottom:1px solid var(--border)">'
                f'<td style="padding:.4rem .75rem;font-size:.88rem;white-space:nowrap;'
                f'position:sticky;left:0;z-index:2;background:var(--white)">'
                f'<a href="{role_href}">{role_name}</a></td>'
                f'{analysis_cells}{breakdown_cells}{model_cells}</tr>'
            )

        # Column-group labels above the rotated column headers
        group_row = '<tr>'
        group_row += '<th style="position:sticky;left:0;z-index:3;background:var(--white)"></th>'
        if child_analyses:
            group_row += group_header_th("Analyses", len(child_analyses), first=True)
        if child_breakdowns:
            group_row += group_header_th("Breakdown structures", len(child_breakdowns),
                                         first=not child_analyses)
        if child_models:
            group_row += group_header_th("Models", len(child_models),
                                         first=not child_analyses and not child_breakdowns)
        group_row += '</tr>'

        col_heads_html = (
                "".join(col_header(a) for a in child_analyses)
                + "".join(col_header(b) for b in child_breakdowns)
                + "".join(col_header(m) for m in child_models)
        )
        thead_html = (
            f'{group_row}'
            f'<tr><th style="padding:.4rem .75rem;text-align:left;font-family:var(--mono);'
            f'font-size:.65rem;font-weight:600;color:var(--muted);letter-spacing:.06em;'
            f'text-transform:uppercase;position:sticky;left:0;z-index:3;'
            f'background:var(--white)">Role</th>{col_heads_html}</tr>'
        )
        matrix_title = "Role × Analysis / Breakdown structure / Model responsibility matrix"

    # ── PAGE: Analysis - 3SE ─────────────────────────────────────────────
    # rows = analyses, cols = roles
    elif is_analysis_page:
        if not child_analyses:
            return ""
        matrix = build_row_matrix([a.get("@id", "") for a in child_analyses])
        col_heads_html = "".join(col_header(r) for r in child_roles)
        table_rows = ""
        for analysis in child_analyses:
            analysis_uri = analysis.get("@id", "")
            analysis_href = href_for_uri(analysis_uri)
            analysis_name = short_label(analysis.get("title", ""))
            cells = "".join(cell_html(matrix[analysis_uri].get(r.get("@id", ""), ""))
                            for r in child_roles)
            table_rows += (
                f'<tr style="border-bottom:1px solid var(--border)">'
                f'<td style="padding:.4rem .75rem;font-size:.88rem;white-space:nowrap;'
                f'position:sticky;left:0;z-index:2;background:var(--white)">'
                f'<a href="{analysis_href}">{analysis_name}</a></td>'
                f'{cells}</tr>'
            )
        thead_html = (
            f'<tr><th style="padding:.4rem .75rem;text-align:left;font-family:var(--mono);'
            f'font-size:.65rem;font-weight:600;color:var(--muted);letter-spacing:.06em;'
            f'text-transform:uppercase;position:sticky;left:0;z-index:3;'
            f'background:var(--white)">Analysis</th>{col_heads_html}</tr>'
        )
        matrix_title = "Analysis × Role responsibility matrix"

    # ── PAGE: Breakdown structure - 3SE ──────────────────────────────────
    # rows = breakdown structures, cols = roles
    elif is_breakdown_page:
        if not child_breakdowns:
            return ""
        matrix = build_row_matrix([b.get("@id", "") for b in child_breakdowns])
        col_heads_html = "".join(col_header(r) for r in child_roles)
        table_rows = ""
        for bd in child_breakdowns:
            bd_uri = bd.get("@id", "")
            bd_href = href_for_uri(bd_uri)
            bd_name = short_label(bd.get("title", ""))
            cells = "".join(cell_html(matrix[bd_uri].get(r.get("@id", ""), ""))
                            for r in child_roles)
            table_rows += (
                f'<tr style="border-bottom:1px solid var(--border)">'
                f'<td style="padding:.4rem .75rem;font-size:.88rem;white-space:nowrap;'
                f'position:sticky;left:0;z-index:2;background:var(--white)">'
                f'<a href="{bd_href}">{bd_name}</a></td>'
                f'{cells}</tr>'
            )
        thead_html = (
            f'<tr><th style="padding:.4rem .75rem;text-align:left;font-family:var(--mono);'
            f'font-size:.65rem;font-weight:600;color:var(--muted);letter-spacing:.06em;'
            f'text-transform:uppercase;position:sticky;left:0;z-index:3;'
            f'background:var(--white)">Breakdown structure</th>{col_heads_html}</tr>'
        )
        matrix_title = "Breakdown structure × Role responsibility matrix"

    # ── PAGE: Conceptual model - 3SE ─────────────────────────────────────
    # rows = conceptual models, cols = roles
    else:
        if not child_models:
            return ""
        matrix = build_row_matrix([m.get("@id", "") for m in child_models])
        col_heads_html = "".join(col_header(r) for r in child_roles)
        table_rows = ""
        for model in child_models:
            model_uri = model.get("@id", "")
            model_href = href_for_uri(model_uri)
            model_name = short_label(model.get("title", ""))
            cells = "".join(cell_html(matrix[model_uri].get(r.get("@id", ""), ""))
                            for r in child_roles)
            table_rows += (
                f'<tr style="border-bottom:1px solid var(--border)">'
                f'<td style="padding:.4rem .75rem;font-size:.88rem;white-space:nowrap;'
                f'position:sticky;left:0;z-index:2;background:var(--white)">'
                f'<a href="{model_href}">{model_name}</a></td>'
                f'{cells}</tr>'
            )
        thead_html = (
            f'<tr><th style="padding:.4rem .75rem;text-align:left;font-family:var(--mono);'
            f'font-size:.65rem;font-weight:600;color:var(--muted);letter-spacing:.06em;'
            f'text-transform:uppercase;position:sticky;left:0;z-index:3;'
            f'background:var(--white)">Model</th>{col_heads_html}</tr>'
        )
        matrix_title = "Model × Role responsibility matrix"

    # ── Legend & wrapper ─────────────────────────────────────────────────
    legend = (
        '<p style="margin-top:.75rem;font-family:var(--mono);font-size:.72rem;'
        'color:var(--muted)">'
        '<strong style="color:var(--text)">R</strong> responsible &nbsp;·&nbsp; '
        '<strong style="color:var(--text2)">A</strong> accountable &nbsp;·&nbsp; '
        '<strong style="color:var(--muted)">S</strong> supporting'
        '</p>'
    )

    return f"""
<div class="card" style="margin-top:1.5rem">
  <h3 style="margin-bottom:1rem">{matrix_title}</h3>
  <div style="overflow-x:auto">
    <table style="border-collapse:collapse;min-width:100%">
      <thead>{thead_html}</thead>
      <tbody>{table_rows}</tbody>
    </table>
  </div>
  {legend}
</div>"""


def render_term_page(term: dict, ref_index: dict, superclass_index: dict | None = None,
                     terms_index: dict[str, dict] | None = None,
                     represents_index: dict[str, list[dict]] | None = None,
                     allocated_by_index: dict[str, list[dict]] | None = None,
                     evaluated_by_index: dict[str, list[dict]] | None = None,
                     fired_by_index: dict[str, list[dict]] | None = None,
                     has_variant_index: dict[str, list[dict]] | None = None,
                     hosted_by_index: dict[str, list[dict]] | None = None,
                     bounds_index: dict[str, list[dict]] | None = None,
                     component_of_index: dict[str, list[dict]] | None = None,
                     skos_match_inverse_index: dict[str, dict[str, list[dict]]] | None = None,
                     shaped_by_index: dict[str, list[dict]] | None = None,
                     activated_by_index: dict[str, list[dict]] | None = None,
                     framed_by_index: dict[str, list[dict]] | None = None,
                     triggered_by_index: dict[str, list[dict]] | None = None,
                     elicited_by_index: dict[str, list[dict]] | None = None,
                     involved_in_index: dict[str, list[dict]] | None = None,
                     characterized_by_index: dict[str, list[dict]] | None = None,
                     denoted_by_index: dict[str, list[dict]] | None = None,
                     instantiates_index: dict[str, list[dict]] | None = None,
                     responsible_role_index: dict[str, list[dict]] | None = None,
                     accountable_role_index: dict[str, list[dict]] | None = None,
                     supporting_role_index: dict[str, list[dict]] | None = None,
                     elaborated_by_index: dict[str, list[dict]] | None = None,
                     expressed_by_index: dict[str, list[dict]] | None = None,
                     shapes_data: dict | None = None,
                     validated_by_index: dict[str, list[dict]] | None = None) -> str:
    title = term.get("title", "*(untitled)*")
    status = term.get("status", "")
    deprecated = term.get("deprecated", False)
    jsonld = clean_jsonld(term)

    # Status + deprecated badges
    badges = ""
    _, s_label, s_color = resolve_status(term)
    if s_label:
        badges += (f'<span class="badge" style="color:{s_color};border-color:{s_color}'
                   f';margin-left:.75rem">{s_label}</span>')
    if deprecated:
        badges += ('<span class="badge" style="color:#ef4444;border-color:#ef4444'
                   ';margin-left:.5rem">Deprecated</span>')

    superseded = term.get("superseded_by", "")
    superseded_html = ""
    if superseded:
        superseded_html = (
            f'<p style="margin-top:.75rem;font-size:.88rem;color:var(--muted)">'
            f'Superseded by {render_uri_link(superseded)}</p>'
        )

    aliases = term.get("aliases", [])
    aliases_html = ""
    if aliases:
        aliases_html = (
            f'<p style="margin-top:.5rem;font-size:.85rem;color:var(--muted)">'
            f'Also known as: {", ".join(aliases)}</p>'
        )

    id_uri = term.get("@id", "")
    id_html = (
        f'<p style="margin-top:.35rem;font-family:var(--mono);font-size:.72rem;'
        f'color:var(--muted2)">{id_uri}</p>'
    ) if id_uri else ""

    description_html = ""
    if desc := term.get("description"):
        desc_escaped = desc.replace("\n", "<br>")
        description_html = f'<blockquote class="definition">{desc_escaped}</blockquote>'

    # Shapes graph: the shapes that involve this class, shown first
    shapes_html = ""
    if shapes_data and term.get("@id"):
        iri = term["@id"]
        edges = [e for e in shapes_data["edges"] if iri in (e["source"], e["target"])]
        if any(e["rel"] != "subClassOf" for e in edges):
            ids = {iri} | {e["source"] for e in edges} | {e["target"] for e in edges}
            subgraph = {"nodes": [n for n in shapes_data["nodes"] if n["id"] in ids], "edges": edges}
            shapes_html = f"""
<div class="card" style="margin-bottom:1.5rem">
  <h3 style="margin-bottom:.75rem">Shapes</h3>
  <p style="font-size:.88rem;color:var(--muted);margin-bottom:1rem">
    The constraints on models that involve this class. A solid link needs at least one value, a dashed link documents a relation without requiring it, a hollow arrow is a subClassOf.
    <a href="{SITE_ROOT}/shapes/">All shapes</a>.
  </p>
  {shapes_widget(subgraph, focus=iri, compact=True)}
</div>"""

    # Classification diagram (recursive subclass/superclass hierarchy)
    classification_html = render_classification_diagram(
        term, superclass_index or {}, terms_index or {})

    # Breakdown structure diagram (only for breakdown structure terms)
    breakdown_html = render_breakdown_diagram(term, terms_index or {},
                                            represents_index or {})

    # Allocates diagram (only for subclasses of analysis-3se)
    analysis_allocates_html = render_analysis_allocates_diagram(
        term, terms_index or {})

    # Term-level allocates diagram (direct allocates + allocated by)
    # Suppressed for analysis subclasses — they get render_analysis_allocates_diagram instead.
    term_allocates_html = (
        render_term_allocates_diagram(term, terms_index or {}, allocated_by_index)
        if not is_analysis_subclass(term) else ""
    )

    # Architecture diagram (for terms containing 'Architecture')
    architecture_html = render_architecture_diagram(
        term, terms_index or {})

    # Variability diagram (for variant terms)
    variability_diagram_html = render_variability_diagram(
        term, terms_index or {})

    # Role × Analysis matrix (only for the Role - 3SE page)
    role_matrix_html = render_role_analysis_matrix(
        term, superclass_index or {})

    notes_html = ""
    if notes := term.get("notes"):
        notes_html = f"""
        <div class="card" style="border-left:3px solid var(--text);border-top:none;
             border-right:none;border-bottom:none;border-radius:0;
             background:var(--bg);padding:1rem 1.25rem;margin-top:1.5rem">
          <p class="section-label" style="margin-bottom:.4rem">Notes</p>
          <p style="font-size:.92rem;color:var(--text2)">{notes}</p>
        </div>"""

    # Hierarchical relations
    def rel_rows(fields_labels):
        out = ""
        for field, label in fields_labels:
            items = term.get(field, [])
            if not items:
                continue
            links = []
            for item in items:
                if isinstance(item, str):
                    uri = item
                    display = None
                else:
                    uri = item.get("@id", "")
                    display = item.get("prefLabel")
                links.append(render_uri_link(uri, display))
            out += (
                f'<tr>'
                f'<td>{label}</td>'
                f'<td>{SEP.join(links)}</td>'
                f'</tr>'
            )
        return out

    hier = rel_rows([("broader", "Broader"), ("narrower", "Narrower"), ("related", "Related")])

    # BFO subclass relation
    bfo_html = ""
    subclass = term.get("subClassOf")
    if subclass:
        uris = [subclass] if isinstance(subclass, str) else subclass
        links = [render_uri_link(uri) for uri in uris]
        bfo_html += (
            f'<tr>'
            f'<td>Subclass of</td>'
            f'<td>{SEP.join(links)}</td>'
            f'</tr>'
        )

    # superClassOf (computed inverse)
    if superclass_index:
        term_id = term.get("@id", "")
        subclasses = superclass_index.get(term_id, [])
        if subclasses:
            links = [render_uri_link(t.get("@id", "")) for t in subclasses]
            bfo_html += (
                f'<tr>'
                f'<td>Superclass of</td>'
                f'<td>{SEP.join(links)}</td>'
                f'</tr>'
            )

    # represents (computed inverse of isRepresentedBy)
    # If other terms declare isRepresentedBy pointing at this term,
    # then this term "represents" those other terms.
    if represents_index:
        term_id = term.get("@id", "")
        represented_terms = represents_index.get(term_id, [])
        if represented_terms:
            links = [render_uri_link(t.get("@id", "")) for t in represented_terms]
            bfo_html += (
                f'<tr>'
                f'<td>Represents</td>'
                f'<td>{SEP.join(links)}</td>'
                f'</tr>'
            )

    # Breakdown structure constituent relations (shown on individual concept pages)
    for field, label in BREAKDOWN_RELATION_LABELS.items():
        val = term.get(field)
        if not val:
            continue
        uris = [val] if isinstance(val, str) else val
        links = [render_uri_link(uri) for uri in uris]
        bfo_html += (
            f'<tr>'
            f'<td>{label}</td>'
            f'<td>{SEP.join(links)}</td>'
            f'</tr>'
        )

    # Allocated by (computed inverse of allocates)
    if allocated_by_index:
        term_id = term.get("@id", "")
        allocating_terms = allocated_by_index.get(term_id, [])
        if allocating_terms:
            links = [render_uri_link(t.get("@id", "")) for t in allocating_terms]
            bfo_html += (
                f'<tr>'
                f'<td>Allocated by</td>'
                f'<td>{SEP.join(links)}</td>'
                f'</tr>'
            )

    # Hosted by (computed inverse of hosts)
    if hosted_by_index:
        term_id = term.get("@id", "")
        hosting_terms = hosted_by_index.get(term_id, [])
        if hosting_terms:
            links = [render_uri_link(t.get("@id", "")) for t in hosting_terms]
            bfo_html += (
                f'<tr>'
                f'<td>Hosted by</td>'
                f'<td>{SEP.join(links)}</td>'
                f'</tr>'
            )

    # Bounds (computed inverse of isBoundedBy)
    if bounds_index:
        term_id = term.get("@id", "")
        bounded_terms = bounds_index.get(term_id, [])
        if bounded_terms:
            links = [render_uri_link(t.get("@id", "")) for t in bounded_terms]
            bfo_html += (
                f'<tr>'
                f'<td>Bounds</td>'
                f'<td>{SEP.join(links)}</td>'
                f'</tr>'
            )

    # Component of (computed inverse of isComposedOf)
    if component_of_index:
        term_id = term.get("@id", "")
        composing_terms = component_of_index.get(term_id, [])
        if composing_terms:
            links = [render_uri_link(t.get("@id", "")) for t in composing_terms]
            bfo_html += (
                f'<tr>'
                f'<td>Component of</td>'
                f'<td>{SEP.join(links)}</td>'
                f'</tr>'
            )

    # Role relations (isResponsibleFor / isAccountableFor / isSupporting) and their inverses

    role_html = ""
    for field, label in ROLE_RELATION_LABELS.items():
        val = term.get(field)
        if not val:
            continue
        uris = [val] if isinstance(val, str) else val
        links = [render_uri_link(uri) for uri in uris]
        role_html += (
            f'<tr>'
            f'<td>{label}</td>'
            f'<td>{SEP.join(links)}</td>'
            f'</tr>'
        )
    for _idx, _label in [
        (responsible_role_index, "Responsible role"),
        (accountable_role_index, "Accountable role"),
        (supporting_role_index, "Supporting role"),
    ]:
        if _idx:
            term_id = term.get("@id", "")
            _src_terms = _idx.get(term_id, [])
            if _src_terms:
                links = [render_uri_link(t.get("@id", "")) for t in _src_terms]
                role_html += (
                    f'<tr>'
                    f'<td>{_label}</td>'
                    f'<td>{SEP.join(links)}</td>'
                    f'</tr>'
                )

    # Exposure relations (exposes)
    exposure_html = ""
    for field, label in EXPOSURE_RELATION_LABELS.items():
        val = term.get(field)
        if not val:
            continue
        uris = [val] if isinstance(val, str) else val
        links = [render_uri_link(uri) for uri in uris]
        exposure_html += (
            f'<tr>'
            f'<td>{label}</td>'
            f'<td>{SEP.join(links)}</td>'
            f'</tr>'
        )

    # Flow/data relations (produces, consumes, conveys)
    flow_html = ""
    for field, label in FLOW_RELATION_LABELS.items():
        val = term.get(field)
        if not val:
            continue
        uris = [val] if isinstance(val, str) else val
        links = [render_uri_link(uri) for uri in uris]
        flow_html += (
            f'<tr>'
            f'<td>{label}</td>'
            f'<td>{SEP.join(links)}</td>'
            f'</tr>'
        )

    # Evaluation relations (evaluates) and its inverse (evaluated by)
    evaluation_html = ""
    for field, label in EVALUATION_RELATION_LABELS.items():
        val = term.get(field)
        if not val:
            continue
        uris = [val] if isinstance(val, str) else val
        links = [render_uri_link(uri) for uri in uris]
        evaluation_html += (
            f'<tr>'
            f'<td>{label}</td>'
            f'<td>{SEP.join(links)}</td>'
            f'</tr>'
        )
    if evaluated_by_index:
        term_id = term.get("@id", "")
        evaluating_terms = evaluated_by_index.get(term_id, [])
        if evaluating_terms:
            links = [render_uri_link(t.get("@id", "")) for t in evaluating_terms]
            evaluation_html += (
                f'<tr>'
                f'<td>Evaluated by</td>'
                f'<td>{SEP.join(links)}</td>'
                f'</tr>'
            )

    if validated_by_index:
        term_id = term.get("@id", "")
        validating_terms = validated_by_index.get(term_id, [])
        if validating_terms:
            links = [render_uri_link(t.get("@id", "")) for t in validating_terms]
            evaluation_html += (
                f'<tr>'
                f'<td>Validated by</td>'
                f'<td>{SEP.join(links)}</td>'
                f'</tr>'
            )

    # State-transition relations (fires) and its inverse (fired by)
    state_transition_html = ""
    for field, label in STATE_TRANSITION_RELATION_LABELS.items():
        val = term.get(field)
        if not val:
            continue
        uris = [val] if isinstance(val, str) else val
        links = [render_uri_link(uri) for uri in uris]
        state_transition_html += (
            f'<tr>'
            f'<td>{label}</td>'
            f'<td>{SEP.join(links)}</td>'
            f'</tr>'
        )
    if fired_by_index:
        term_id = term.get("@id", "")
        firing_terms = fired_by_index.get(term_id, [])
        if firing_terms:
            links = [render_uri_link(t.get("@id", "")) for t in firing_terms]
            state_transition_html += (
                f'<tr>'
                f'<td>Fired by</td>'
                f'<td>{SEP.join(links)}</td>'
                f'</tr>'
            )

    # Variability relations (isVariantOf) and its inverse (has variant)
    variability_html = ""
    for field, label in VARIABILITY_RELATION_LABELS.items():
        val = term.get(field)
        if not val:
            continue
        uris = [val] if isinstance(val, str) else val
        links = [render_uri_link(uri) for uri in uris]
        variability_html += (
            f'<tr>'
            f'<td>{label}</td>'
            f'<td>{SEP.join(links)}</td>'
            f'</tr>'
        )
    if has_variant_index:
        term_id = term.get("@id", "")
        variant_terms = has_variant_index.get(term_id, [])
        if variant_terms:
            links = [render_uri_link(t.get("@id", "")) for t in variant_terms]
            variability_html += (
                f'<tr>'
                f'<td>Has variant</td>'
                f'<td>{SEP.join(links)}</td>'
                f'</tr>'
            )

    # Context/causal relations and their inverses
    context_causal_html = ""
    for field, label in CONTEXT_CAUSAL_RELATION_LABELS.items():
        val = term.get(field)
        if not val:
            continue
        uris = [val] if isinstance(val, str) else val
        links = [render_uri_link(uri) for uri in uris]
        context_causal_html += (
            f'<tr>'
            f'<td>{label}</td>'
            f'<td>{SEP.join(links)}</td>'
            f'</tr>'
        )
    for _idx, _label in [
        (shaped_by_index, "Shaped by"),
        (activated_by_index, "Activated by"),
        (framed_by_index, "Framed by"),
        (triggered_by_index, "Triggered by"),
        (elicited_by_index, "Elicited by"),
        (involved_in_index, "Involved in"),
        (characterized_by_index, "Characterized by"),
    ]:
        if _idx:
            term_id = term.get("@id", "")
            _src_terms = _idx.get(term_id, [])
            if _src_terms:
                links = [render_uri_link(t.get("@id", "")) for t in _src_terms]
                context_causal_html += (
                    f'<tr>'
                    f'<td>{_label}</td>'
                    f'<td>{SEP.join(links)}</td>'
                    f'</tr>'
                )

    # Denotation/instantiation relations (denotes, isInstantiatedBy) and their inverses
    denotation_html = ""
    for field, label in DENOTATION_RELATION_LABELS.items():
        val = term.get(field)
        if not val:
            continue
        uris = [val] if isinstance(val, str) else val
        links = [render_uri_link(uri) for uri in uris]
        denotation_html += (
            f'<tr>'
            f'<td>{label}</td>'
            f'<td>{SEP.join(links)}</td>'
            f'</tr>'
        )
    for _idx, _label in [
        (denoted_by_index, "Denoted by"),
        (instantiates_index, "Instantiates"),
        (elaborated_by_index, "Elaborated by"),
        (expressed_by_index, "Expressed by"),
    ]:
        if _idx:
            term_id = term.get("@id", "")
            _src_terms = _idx.get(term_id, [])
            if _src_terms:
                links = [render_uri_link(t.get("@id", "")) for t in _src_terms]
                denotation_html += (
                    f'<tr>'
                    f'<td>{_label}</td>'
                    f'<td>{SEP.join(links)}</td>'
                    f'</tr>'
                )

    match = rel_rows([
        ("exactMatch", "Exact match"), ("closeMatch", "Close match"),
        ("broadMatch", "Broad match"), ("narrowMatch", "Narrow match"),
        ("relatedMatch", "Related match"),
    ])
    if skos_match_inverse_index:
        term_id = term.get("@id", "")
        inv = skos_match_inverse_index.get(term_id, {})
        for prop, label in [
            ("exactMatch", "Exact match of"), ("closeMatch", "Close match of"),
            ("broadMatch", "Broad match of"), ("narrowMatch", "Narrow match of"),
            ("relatedMatch", "Related match of"),
        ]:
            src_terms = inv.get(prop, [])
            if src_terms:
                links = [render_uri_link(t.get("@id", "")) for t in src_terms]
                match += (
                    f'<tr>'
                    f'<td>{label}</td>'
                    f'<td>{SEP.join(links)}</td>'
                    f'</tr>'
                )
    relations_html = ""
    if hier or bfo_html or role_html or exposure_html or flow_html or evaluation_html or state_transition_html or variability_html or context_causal_html or denotation_html or match:
        sep1 = '<tr><td colspan="2" style="padding:.25rem 0"></td></tr>' if hier and (
                bfo_html or role_html or exposure_html or flow_html or evaluation_html or state_transition_html or variability_html or context_causal_html or denotation_html or match) else ""
        sep2 = '<tr><td colspan="2" style="padding:.25rem 0"></td></tr>' if bfo_html and (
                role_html or exposure_html or flow_html or evaluation_html or state_transition_html or variability_html or context_causal_html or denotation_html or match) else ""
        sep3 = '<tr><td colspan="2" style="padding:.25rem 0"></td></tr>' if role_html and (
                exposure_html or flow_html or evaluation_html or state_transition_html or variability_html or context_causal_html or denotation_html or match) else ""
        sep4 = '<tr><td colspan="2" style="padding:.25rem 0"></td></tr>' if exposure_html and (
                flow_html or evaluation_html or state_transition_html or variability_html or context_causal_html or denotation_html or match) else ""
        sep5 = '<tr><td colspan="2" style="padding:.25rem 0"></td></tr>' if flow_html and (
                evaluation_html or state_transition_html or variability_html or context_causal_html or denotation_html or match) else ""
        sep6 = '<tr><td colspan="2" style="padding:.25rem 0"></td></tr>' if evaluation_html and (
                state_transition_html or variability_html or context_causal_html or denotation_html or match) else ""
        sep7 = '<tr><td colspan="2" style="padding:.25rem 0"></td></tr>' if state_transition_html and (
                variability_html or context_causal_html or denotation_html or match) else ""
        sep8 = '<tr><td colspan="2" style="padding:.25rem 0"></td></tr>' if variability_html and (
                context_causal_html or denotation_html or match) else ""
        sep9 = '<tr><td colspan="2" style="padding:.25rem 0"></td></tr>' if context_causal_html and (
                denotation_html or match) else ""
        sep10 = '<tr><td colspan="2" style="padding:.25rem 0"></td></tr>' if denotation_html and match else ""
        relations_html = f"""
        <div class="card" style="margin-top:1.5rem">
          <h3 style="margin-bottom:1rem">Relations</h3>
          <table class="relations-table">{hier}{sep1}{bfo_html}{sep2}{role_html}{sep3}{exposure_html}{sep4}{flow_html}{sep5}{evaluation_html}{sep6}{state_transition_html}{sep7}{variability_html}{sep8}{context_causal_html}{sep9}{denotation_html}{sep10}{match}</table>
        </div>"""

    # isReferencedBy
    refs_html = ""
    if is_ref_by := term.get("isReferencedBy", []):
        ref_links = []
        for uri in is_ref_by:
            ref = ref_index.get(uri)
            label = ref.get("title", stem_from_uri(uri)) if ref else stem_from_uri(uri)
            ref_links.append(render_uri_link(uri, label))
        refs_html = f"""
        <div class="card" style="margin-top:1.5rem">
          <h3 style="margin-bottom:.75rem">Source References</h3>
          <p style="font-size:.9rem">{SEP.join(ref_links)}</p>
        </div>"""

    # Provenance
    prov = []
    if c := term.get("entryCreated"):   prov.append(f"Created {c}")
    if m := term.get("entryModified"):  prov.append(f"Modified {m}")
    if cr := agent_names(term.get("entryCreator")): prov.append(f"by {', '.join(cr)}")
    prov_html = f'<div class="provenance">{SEP.join(prov)}</div>' if prov else ""

    body = f"""
<nav class="breadcrumb">
  <a href="{SITE_ROOT}/">Index</a>
  <span>/</span>
  <a href="{SITE_ROOT}/terms/">Terms</a>
  <span>/</span>
  <span>{title}</span>
</nav>

<div style="margin-bottom:2rem">
  <div style="display:flex;align-items:baseline;gap:.75rem;flex-wrap:wrap">
    <h1>{title}</h1>{badges}
  </div>
  {id_html}
  {aliases_html}
  {superseded_html}
  {description_html}
</div>

{shapes_html}
{classification_html}
{term_allocates_html}
{breakdown_html}
{analysis_allocates_html}
{architecture_html}
{variability_diagram_html}
{role_matrix_html}
{notes_html}
{relations_html}
{refs_html}

<div class="card" style="margin-top:1.5rem">
  <h3 style="margin-bottom:.75rem">JSON-LD</h3>
  <pre class="code-block">{json.dumps(jsonld, indent=2, ensure_ascii=False)}</pre>
  <p style="margin-top:.75rem;font-size:.8rem;color:var(--muted)">
    Raw JSON-LD: <a href="./index.jsonld">index.jsonld</a>
  </p>
</div>

{prov_html}
"""
    return html_shell(title, body, jsonld=jsonld,
                      description=term.get("description", "")[:160])


# ---------------------------------------------------------------------------
# Reference page
# ---------------------------------------------------------------------------

def render_reference_page(ref: dict,
                          referenced_terms_index: dict[str, list[dict]] | None = None,
                          terms_index: dict[str, dict] | None = None) -> str:
    title = ref.get("title", "*(untitled)*")
    jsonld = clean_jsonld(ref)
    bib_type = bibo_type_label(ref.get("@type"))

    id_uri = ref.get("@id", "")
    id_html = (
        f'<p style="margin-top:.35rem;font-family:var(--mono);font-size:.72rem;'
        f'color:var(--muted2)">{id_uri}</p>'
    ) if id_uri else ""

    _, rs_label, rs_color = resolve_status(ref)
    status_badge_html = ""
    if rs_label:
        status_badge_html = (
            f'<span class="badge" style="color:{rs_color};border-color:{rs_color};'
            f'margin-left:.75rem">{rs_label}</span>'
        )

    type_html = (
        f'<p style="margin-top:.35rem;font-family:var(--mono);font-size:.78rem;'
        f'color:var(--green)">{bib_type}</p>'
    ) if bib_type else ""

    abstract_html = ""
    if ab := ref.get("abstract"):
        abstract_html = f'<blockquote class="definition">{ab}</blockquote>'

    def bib_row(label: str, value: str) -> str:
        return f"<tr><td>{label}</td><td>{value}</td></tr>"

    bib_rows = ""
    if authors := agent_names(ref.get("authorList") or ref.get("creator")):
        bib_rows += bib_row("Authors", ", ".join(authors))
    if editors := agent_names(ref.get("editorList")):
        bib_rows += bib_row("Editors", ", ".join(editors))
    if pub := ref.get("publisher"):
        name = pub.get("name", pub) if isinstance(pub, dict) else pub
        bib_rows += bib_row("Publisher", str(name))
    if issued := ref.get("issued"):
        bib_rows += bib_row("Issued", issued)
    elif date := ref.get("date"):
        bib_rows += bib_row("Date", date)
    if ed := ref.get("edition"):     bib_rows += bib_row("Edition", ed)
    if num := ref.get("number"):      bib_rows += bib_row("Number", num)
    for f, l in [("volume", "Volume"), ("issue", "Issue")]:
        if v := ref.get(f): bib_rows += bib_row(l, str(v))
    if ps := ref.get("pageStart"):
        pe = ref.get("pageEnd")
        bib_rows += bib_row("Pages", f"{ps}–{pe}" if pe else str(ps))
    for f, l in [("doi", "DOI"), ("isbn13", "ISBN-13"), ("isbn10", "ISBN-10"), ("issn", "ISSN")]:
        if v := ref.get(f):
            bib_rows += bib_row(l, f'<code style="font-family:var(--mono)">{v}</code>')
    if uri := ref.get("uri") or ref.get("url"):
        bib_rows += bib_row("URL", f'<a href="{uri}" target="_blank" rel="noopener">{uri} ↗</a>')

    bib_html = ""
    if bib_rows:
        bib_html = f"""
        <div class="card" style="margin-top:1.5rem">
          <h3 style="margin-bottom:1rem">Bibliographic Details</h3>
          <table class="bib-table">{bib_rows}</table>
        </div>"""

    # Referenced terms/properties: all terms/properties that cite this reference
    ref_uri = ref.get("@id", "")
    referenced_terms_html = ""
    if referenced_terms_index and ref_uri:
        citing = referenced_terms_index.get(ref_uri, [])
        if citing:
            citing_sorted = sorted(citing, key=lambda e: e.get("title", ""))
            has_terms = any(e.get("@id", "").startswith(BASE_IRIS["terms"]) for e in citing_sorted)
            has_props = any(e.get("@id", "").startswith(BASE_IRIS["properties"]) for e in citing_sorted)
            if has_terms and has_props:
                section_title = "Referenced Terms and Properties"
            elif has_props:
                section_title = "Referenced Properties"
            else:
                section_title = "Referenced Terms"
            term_links = [render_uri_link(e.get("@id", ""), e.get("title", stem_from_uri(e.get("@id", ""))))
                          for e in citing_sorted]
            referenced_terms_html = f"""
        <div class="card" style="margin-top:1.5rem">
          <h3 style="margin-bottom:.75rem">{section_title}</h3>
          <p style="font-size:.9rem">{SEP.join(term_links)}</p>
        </div>"""

    prov = []
    if c := ref.get("entryCreated"):  prov.append(f"Created {c}")
    if m := ref.get("entryModified"): prov.append(f"Modified {m}")
    if cr := agent_names(ref.get("entryCreator")): prov.append(f"by {', '.join(cr)}")
    prov_html = f'<div class="provenance">{SEP.join(prov)}</div>' if prov else ""

    body = f"""
<nav class="breadcrumb">
  <a href="{SITE_ROOT}/">Index</a>
  <span>/</span>
  <a href="{SITE_ROOT}/references/">References</a>
  <span>/</span>
  <span>{title}</span>
</nav>

<div style="margin-bottom:2rem">
  <div style="display:flex;align-items:baseline;gap:.75rem;flex-wrap:wrap">
    <h1>{title}</h1>{status_badge_html}
  </div>
  {id_html}
  {type_html}
  {abstract_html}
</div>

{bib_html}
{referenced_terms_html}

<div class="card" style="margin-top:1.5rem">
  <h3 style="margin-bottom:.75rem">JSON-LD</h3>
  <pre class="code-block">{json.dumps(jsonld, indent=2, ensure_ascii=False)}</pre>
  <p style="margin-top:.75rem;font-size:.8rem;color:var(--muted)">
    Raw JSON-LD: <a href="./index.jsonld">index.jsonld</a>
  </p>
</div>

{prov_html}
"""
    return html_shell(title, body, jsonld=jsonld,
                      description=ref.get("abstract", title)[:160])


# ---------------------------------------------------------------------------
# Property page
# ---------------------------------------------------------------------------

def render_property_page(prop: dict, ref_index: dict[str, dict]) -> str:
    title = prop.get("title", "*(untitled)*")
    jsonld = clean_jsonld(prop)
    id_uri = prop.get("@id", "")

    id_html = (
        f'<p style="margin-top:.35rem;font-family:var(--mono);font-size:.72rem;'
        f'color:var(--muted2)">{id_uri}</p>'
    ) if id_uri else ""

    _, rs_label, rs_color = resolve_status(prop)
    status_badge_html = ""
    if rs_label:
        status_badge_html = (
            f'<span class="badge" style="color:{rs_color};border-color:{rs_color};'
            f'margin-left:.75rem">{rs_label}</span>'
        )

    description_html = ""
    if desc := prop.get("description"):
        desc_escaped = desc.replace("\n", "<br>")
        description_html = f'<blockquote class="definition">{desc_escaped}</blockquote>'

    # ── Relations rows ──
    def prop_rel_row(label: str, value: str) -> str:
        return f"<tr><td>{label}</td><td>{value}</td></tr>"

    rel_rows_html = ""

    # domain
    if domain := prop.get("domain", ""):
        if is_internal_uri(domain):
            rel_rows_html += prop_rel_row("Domain", render_uri_link(domain))
        else:
            rel_rows_html += prop_rel_row(
                "Domain",
                f'<code style="font-family:var(--mono);font-size:.82rem">{domain}</code>'
            )

    # range
    if range_val := prop.get("range", ""):
        if is_internal_uri(range_val):
            rel_rows_html += prop_rel_row("Range", render_uri_link(range_val))
        else:
            rel_rows_html += prop_rel_row(
                "Range",
                f'<code style="font-family:var(--mono);font-size:.82rem">{range_val}</code>'
            )

    # subPropertyOf
    sub_of = prop.get("subPropertyOf", [])
    if isinstance(sub_of, str):
        sub_of = [sub_of]
    if sub_of:
        links = [render_uri_link(uri) for uri in sub_of]
        rel_rows_html += prop_rel_row("Sub-property of", SEP.join(links))

    relations_html = ""
    if rel_rows_html:
        relations_html = f"""
        <div class="card" style="margin-top:1.5rem">
          <h3 style="margin-bottom:1rem">Relations</h3>
          <table class="relations-table">{rel_rows_html}</table>
        </div>"""

    # ── isReferencedBy ──
    refs_html = ""
    if is_ref_by := prop.get("isReferencedBy", []):
        if isinstance(is_ref_by, str):
            is_ref_by = [is_ref_by]
        ref_links = []
        for uri in is_ref_by:
            ref = ref_index.get(uri)
            label = ref.get("title", stem_from_uri(uri)) if ref else stem_from_uri(uri)
            ref_links.append(render_uri_link(uri, label))
        refs_html = f"""
        <div class="card" style="margin-top:1.5rem">
          <h3 style="margin-bottom:.75rem">Source References</h3>
          <p style="font-size:.9rem">{SEP.join(ref_links)}</p>
        </div>"""

    # ── Provenance ──
    prov = []
    if c := prop.get("entryCreated"):   prov.append(f"Created {c}")
    if m := prop.get("entryModified"):  prov.append(f"Modified {m}")
    if cr := agent_names(prop.get("entryCreator")): prov.append(f"by {', '.join(cr)}")
    prov_html = f'<div class="provenance">{SEP.join(prov)}</div>' if prov else ""

    body = f"""
<nav class="breadcrumb">
  <a href="{SITE_ROOT}/">Index</a>
  <span>/</span>
  <a href="{SITE_ROOT}/properties/">Properties</a>
  <span>/</span>
  <span>{title}</span>
</nav>

<div style="margin-bottom:2rem">
  <div style="display:flex;align-items:baseline;gap:.75rem;flex-wrap:wrap">
    <h1>{title}</h1>{status_badge_html}
  </div>
  {id_html}
  {description_html}
</div>

{relations_html}
{refs_html}

<div class="card" style="margin-top:1.5rem">
  <h3 style="margin-bottom:.75rem">JSON-LD</h3>
  <pre class="code-block">{json.dumps(jsonld, indent=2, ensure_ascii=False)}</pre>
  <p style="margin-top:.75rem;font-size:.8rem;color:var(--muted)">
    Raw JSON-LD: <a href="./index.jsonld">index.jsonld</a>
  </p>
</div>

{prov_html}
"""
    return html_shell(title, body, jsonld=jsonld,
                      description=prop.get("description", "")[:160])


# ---------------------------------------------------------------------------
# Domain page
# ---------------------------------------------------------------------------

def render_domain_page(domain: dict, terms_index: dict[str, dict]) -> str:
    title = domain.get("title", "*(untitled)*")
    jsonld = clean_jsonld(domain)
    id_uri = domain.get("@id", "")

    id_html = (
        f'<p style="margin-top:.35rem;font-family:var(--mono);font-size:.72rem;'
        f'color:var(--muted2)">{id_uri}</p>'
    ) if id_uri else ""

    _, rs_label, rs_color = resolve_status(domain)
    status_badge_html = ""
    if rs_label:
        status_badge_html = (
            f'<span class="badge" style="color:{rs_color};border-color:{rs_color};'
            f'margin-left:.75rem">{rs_label}</span>'
        )

    description_html = ""
    if desc := domain.get("description"):
        desc_escaped = desc.replace("\n", "<br>")
        description_html = f'<blockquote class="definition">{desc_escaped}</blockquote>'

    notes_html = ""
    if notes := domain.get("notes"):
        notes_html = (
            f'<p style="margin-top:1rem;color:var(--text2);font-size:.92rem">{notes}</p>'
        )

    # ── Members (3se-onto analysis concepts this domain is accountable for) ──
    members = domain.get("members", [])
    if isinstance(members, str):
        members = [members]
    if members:
        links = []
        for uri in members:
            term = terms_index.get(uri)
            label = term.get("title", stem_from_uri(uri)) if term else stem_from_uri(uri)
            links.append(render_uri_link(uri, label))
        members_html = f"""
        <div class="card" style="margin-top:1.5rem">
          <h3 style="margin-bottom:.75rem">Members</h3>
          <p style="font-size:.9rem">{SEP.join(links)}</p>
        </div>"""
    else:
        members_html = """
        <div class="card" style="margin-top:1.5rem">
          <h3 style="margin-bottom:.75rem">Members</h3>
          <p style="font-size:.9rem;color:var(--muted)">No 3se-onto analysis concept is
          accountable for this domain yet.</p>
        </div>"""

    # ── Provenance ──
    prov = []
    if c := domain.get("entryCreated"):   prov.append(f"Created {c}")
    if m := domain.get("entryModified"):  prov.append(f"Modified {m}")
    if cr := agent_names(domain.get("entryCreator")): prov.append(f"by {', '.join(cr)}")
    prov_html = f'<div class="provenance">{SEP.join(prov)}</div>' if prov else ""

    body = f"""
<nav class="breadcrumb">
  <a href="{SITE_ROOT}/">Index</a>
  <span>/</span>
  <a href="{SITE_ROOT}/domains/">Domains</a>
  <span>/</span>
  <span>{title}</span>
</nav>

<div style="margin-bottom:2rem">
  <div style="display:flex;align-items:baseline;gap:.75rem;flex-wrap:wrap">
    <h1>{title}</h1>{status_badge_html}
  </div>
  {id_html}
  {description_html}
  {notes_html}
</div>

{members_html}

<div class="card" style="margin-top:1.5rem">
  <h3 style="margin-bottom:.75rem">JSON-LD</h3>
  <pre class="code-block">{json.dumps(jsonld, indent=2, ensure_ascii=False)}</pre>
  <p style="margin-top:.75rem;font-size:.8rem;color:var(--muted)">
    Raw JSON-LD: <a href="./index.jsonld">index.jsonld</a>
  </p>
</div>

{prov_html}
"""
    return html_shell(title, body, jsonld=jsonld,
                      description=domain.get("description", "")[:160])


# ---------------------------------------------------------------------------
# Directory listing pages
# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------
# Shapes page — interactive graph of the shapes declared in the terms
# ---------------------------------------------------------------------------

SHAPES_CSS = """
.shapes-layout { display:grid; grid-template-columns:200px minmax(0,1fr) 280px; gap:1rem; align-items:start; }
@media (max-width:1100px) { .shapes-layout { grid-template-columns:1fr; } }
.shapes-box { background:#fff; border:1px solid var(--border); border-radius:var(--radius); padding:.8rem; font-size:.85rem; }
.shapes-box h2 { font-size:.8rem; text-transform:uppercase; letter-spacing:.05em; color:var(--muted); margin:0 0 .5rem; }
.shapes-box + .shapes-box { margin-top:1rem; }
#shapes-search { width:100%; box-sizing:border-box; padding:.4rem .5rem; border:1px solid var(--border2); border-radius:var(--radius); }
.rel-row { display:flex; align-items:center; gap:.4rem; padding:.1rem 0; cursor:pointer; }
.rel-row .swatch { width:14px; height:3px; display:inline-block; }
.rel-row small { color:var(--muted); margin-left:auto; }
#shapes-wrap { position:relative; }
.shapes-zoom { position:absolute; top:.6rem; right:.6rem; display:flex; flex-direction:column; gap:.3rem; }
.shapes-zoom button { width:2rem; height:2rem; background:var(--white); border:1px solid var(--border2); border-radius:var(--radius);
  font-family:var(--sans); font-size:1rem; line-height:1; color:var(--text); cursor:pointer; transition:border-color .15s; }
.shapes-zoom button:hover { border-color:var(--text); }
.filter-bar label.check input { flex:none; min-width:0; padding:0; }
.filter-bar label.check { display:flex; align-items:center; gap:.4rem; font-size:.88rem; color:var(--text2); cursor:pointer; white-space:nowrap; }
#shapes-canvas { background:#fff; border:1px solid var(--border); border-radius:var(--radius); height:78vh; min-height:420px; }
.shapes-compact #shapes-canvas { height:60vh; }
#shapes-canvas svg { width:100%; height:100%; display:block; cursor:grab; }
#shapes-panel .shape-item { border-top:1px solid var(--border); padding:.5rem 0; }
#shapes-panel .shape-item:first-of-type { border-top:0; }
#shapes-panel .meta { color:var(--muted); font-size:.75rem; }
.node-label { font-size:10px; fill:var(--text); pointer-events:none; paint-order:stroke; stroke:#fff; stroke-width:3px; }
"""

SHAPES_JS = """
const data = __DATA__;
const palette = ['#1a5faa','#c2410c','#15803d','#7e22ce','#b91c1c','#0e7490','#a16207','#be185d','#4d7c0f','#334155','#0369a1','#9a3412','#6d28d9','#047857'];
const rels = [...new Set(data.edges.map(e => e.rel))].sort();
const color = Object.fromEntries(rels.map((r, i) => [r, palette[i % palette.length]]));
const isSub = e => e.rel === 'subClassOf';
color.subClassOf = '#6b7280';
const nodeById = Object.fromEntries(data.nodes.map(n => [n.id, n]));
const state = {hidden: new Set(), minOnly: false, selected: null};
const svg = d3.select('#shapes-canvas svg');
const root = svg.append('g');
let scale = 1;
const zoom = d3.zoom().scaleExtent([0.1, 6]).on('zoom', ev => { scale = ev.transform.k; root.attr('transform', ev.transform); if (!state.selected) labels.attr('display', scale > 1.4 ? null : 'none'); });
svg.call(zoom);
const defs = svg.append('defs');
rels.forEach(r => defs.append('marker').attr('id', 'arrow-' + r).attr('viewBox', '0 -4 8 8').attr('refX', 16).attr('refY', 0)
  .attr('markerWidth', r === 'subClassOf' ? 9 : 6).attr('markerHeight', r === 'subClassOf' ? 9 : 6).attr('orient', 'auto').append('path')
  .attr('d', r === 'subClassOf' ? 'M0,-3.5L7,0L0,3.5Z' : 'M0,-4L8,0L0,4').attr('fill', r === 'subClassOf' ? '#fff' : color[r])
  .attr('stroke', r === 'subClassOf' ? color[r] : null));
let link = root.append('g').selectAll('line'), node = root.append('g').selectAll('circle'), labels = root.append('g').selectAll('text');
let sim = null;
const counts = {};
data.edges.forEach(e => counts[e.rel] = (counts[e.rel] || 0) + 1);

const relBox = document.getElementById('shapes-rels');
rels.forEach(r => {
  const row = document.createElement('label'); row.className = 'rel-row';
  row.innerHTML = '<input type="checkbox" checked> <span class="swatch" style="background:' + color[r] + '"></span> ' + r + ' <small>' + counts[r] + '</small>';
  row.querySelector('input').addEventListener('change', ev => { ev.target.checked ? state.hidden.delete(r) : state.hidden.add(r); draw(); });
  relBox.appendChild(row);
});
document.getElementById('shapes-min').addEventListener('change', ev => { state.minOnly = ev.target.checked; draw(); });
document.getElementById('shapes-all').addEventListener('click', () => { state.hidden.clear(); relBox.querySelectorAll('input').forEach(i => i.checked = true); draw(); });
document.getElementById('shapes-none').addEventListener('click', () => { rels.forEach(r => state.hidden.add(r)); relBox.querySelectorAll('input').forEach(i => i.checked = false); draw(); });
const list = document.getElementById('shapes-terms');
data.nodes.forEach(n => { const o = document.createElement('option'); o.value = n.label; list.appendChild(o); });
document.getElementById('shapes-search').addEventListener('change', ev => {
  const n = data.nodes.find(x => x.label.toLowerCase() === ev.target.value.trim().toLowerCase());
  if (n) select(n.id);
});

function visibleEdges() { return data.edges.filter(e => !state.hidden.has(e.rel) && (!state.minOnly || isSub(e) || e.min >= 1)); }
function neighbours(id) {
  const s = new Set([id]);
  visibleEdges().forEach(e => { if (e.source === id || e.source.id === id) s.add(e.target.id || e.target); if (e.target === id || e.target.id === id) s.add(e.source.id || e.source); });
  return s;
}
function ends(e) { return [e.source.id || e.source, e.target.id || e.target]; }

function draw() {
  const edges = visibleEdges().map(e => ({...e}));
  const ids = new Set(edges.flatMap(e => [e.source, e.target]));
  const nodes = data.nodes.filter(n => ids.has(n.id) || n.id === state.selected).map(n => ({...n}));
  const degree = {}; edges.forEach(e => { degree[e.source] = (degree[e.source] || 0) + 1; degree[e.target] = (degree[e.target] || 0) + 1; });
  const nSub = edges.filter(isSub).length;
  document.getElementById('shapes-count').textContent = nodes.length + ' classes, ' + (edges.length - nSub) + ' constraints and ' + nSub + ' subClassOf shown';
  link = link.data(edges, e => e.source + e.target + e.rel + e.focus + e.min + e.max).join('line')
    .attr('stroke', e => color[e.rel]).attr('stroke-width', e => e.min >= 1 ? 1.8 : 1)
    .attr('stroke-dasharray', e => isSub(e) || e.min >= 1 ? null : '4 3').attr('marker-end', e => 'url(#arrow-' + e.rel + ')');
  link.selectAll('title').remove();
  link.append('title').text(e => isSub(e) ? nodeById[e.source.id || e.source].label + ' subClassOf ' + nodeById[e.target.id || e.target].label : e.message);
  node = node.data(nodes, n => n.id).join('circle')
    .attr('r', n => 4 + Math.min(10, Math.sqrt(degree[n.id] || 1) * 1.6))
    .attr('fill', n => n.external ? '#9ca3af' : '#1a5faa').attr('stroke', '#fff').attr('stroke-width', 1.5).style('cursor', 'pointer')
    .on('click', (ev, n) => { ev.stopPropagation(); select(n.id); })
    .call(d3.drag().on('start', (ev, n) => { if (!ev.active) sim.alphaTarget(.3).restart(); n.fx = n.x; n.fy = n.y; })
      .on('drag', (ev, n) => { n.fx = ev.x; n.fy = ev.y; }).on('end', (ev, n) => { if (!ev.active) sim.alphaTarget(0); n.fx = null; n.fy = null; }));
  node.selectAll('title').remove();
  node.append('title').text(n => n.label);
  labels = labels.data(nodes, n => n.id).join('text').attr('class', 'node-label').attr('dx', 9).attr('dy', 3).text(n => n.label);
  if (sim) sim.stop();
  const box = document.getElementById('shapes-canvas').getBoundingClientRect();
  sim = d3.forceSimulation(nodes).force('link', d3.forceLink(edges).id(n => n.id).distance(70).strength(.4))
    .force('charge', d3.forceManyBody().strength(-160)).force('center', d3.forceCenter(box.width / 2, box.height / 2))
    .force('x', d3.forceX(box.width / 2).strength(.05)).force('y', d3.forceY(box.height / 2).strength(.05))
    .force('collide', d3.forceCollide(12)).on('tick', () => {
      link.attr('x1', e => e.source.x).attr('y1', e => e.source.y).attr('x2', e => e.target.x).attr('y2', e => e.target.y);
      node.attr('cx', n => n.x).attr('cy', n => n.y); labels.attr('x', n => n.x).attr('y', n => n.y);
    });
  highlight();
}

function highlight() {
  if (!state.selected) { node.attr('opacity', 1).attr('stroke', '#fff'); link.attr('opacity', .7); labels.attr('opacity', 1).attr('display', scale > 1.4 ? null : 'none'); return; }
  const near = neighbours(state.selected);
  node.attr('opacity', n => near.has(n.id) ? 1 : .08).attr('stroke', n => n.id === state.selected ? '#0d1b2a' : '#fff');
  labels.attr('opacity', n => near.has(n.id) ? 1 : 0).attr('display', null);
  link.attr('opacity', e => { const [a, b] = ends(e); return a === state.selected || b === state.selected ? 1 : .05; });
}

function fit(ids) {
  const pts = node.data().filter(n => ids.has(n.id));
  if (!pts.length) return;
  const box = document.getElementById('shapes-canvas').getBoundingClientRect();
  const x0 = d3.min(pts, n => n.x), x1 = d3.max(pts, n => n.x), y0 = d3.min(pts, n => n.y), y1 = d3.max(pts, n => n.y);
  const k = Math.min(3, 0.85 / Math.max((x1 - x0) / box.width, (y1 - y0) / box.height, 0.05));
  svg.transition().duration(500).call(zoom.transform, d3.zoomIdentity.translate(box.width / 2, box.height / 2).scale(k).translate(-(x0 + x1) / 2, -(y0 + y1) / 2));
}

function select(id) {
  state.selected = id;
  if (!svg.selectAll('circle').filter(n => n.id === id).size()) draw(); else highlight();
  setTimeout(() => fit(neighbours(id)), 900);
  const n = nodeById[id], panel = document.getElementById('shapes-panel');
  const mine = data.edges.filter(e => e.source === id || e.target === id);
  const card = e => {
    const out = e.source === id;
    const other = nodeById[out ? e.target : e.source].label;
    if (isSub(e)) return '<div class="shape-item"><b style="color:' + color[e.rel] + '">' + e.rel + '</b> ' + (out ? '&rarr; ' : '&larr; ') + other + '</div>';
    const card = e.max == null ? (e.min >= 1 ? 'at least ' + e.min : 'any number') : (e.min === e.max ? 'exactly ' + e.min : e.min + ' to ' + e.max);
    return '<div class="shape-item"><b style="color:' + color[e.rel] + '">' + e.rel + '</b> ' + (out ? '&rarr; ' : '&larr; ') + other +
      '<div>' + e.message + '</div><div class="meta">' + card + ' on ' + nodeById[e.focus].label +
      (e.exempt.length ? ' · except ' + e.exempt.join(', ') : '') + (e.except.length ? ' · not ' + e.except.join(', ') : '') + ' · declared in ' + e.owner + '</div></div>';
  };
  panel.innerHTML = '<h2>' + (n.href ? '<a href="' + n.href + '">' + n.label + '</a>' : n.label) + '</h2>' +
    '<p class="meta">' + mine.filter(e => !isSub(e)).length + ' shape(s) involve this class</p>' + mine.map(card).join('');
}
const zoomBy = k => svg.transition().duration(250).call(zoom.scaleBy, k);
document.getElementById('shapes-zin').addEventListener('click', () => zoomBy(1.5));
document.getElementById('shapes-zout').addEventListener('click', () => zoomBy(1 / 1.5));
document.getElementById('shapes-fit').addEventListener('click', () => fit(new Set(node.data().map(n => n.id))));
svg.on('click', () => { state.selected = null; document.getElementById('shapes-panel').innerHTML = '<p class="meta">Click a class to list its shapes.</p>'; highlight(); });
draw();
const focus = __FOCUS__;
if (focus) select(focus);
"""


def shapes_widget(graph: dict, focus: str | None = None, compact: bool = False) -> str:
    """Return the interactive graph of shapes (styles, markup and script).

    *focus* is the IRI of the class to select at load; *compact* makes the
    canvas shorter, for a term page.
    """
    payload = json.dumps(graph, ensure_ascii=False).replace("</", "<\\/")
    script = SHAPES_JS.replace("__DATA__", payload).replace("__FOCUS__", json.dumps(focus))
    return f"""<style>{SHAPES_CSS}</style>
<div class="{'shapes-compact' if compact else ''}">
<div class="filter-bar">
  <input id="shapes-search" type="search" list="shapes-terms" placeholder="Search a class…" autocomplete="off">
  <datalist id="shapes-terms"></datalist>
  <label class="check"><input type="checkbox" id="shapes-min"> min 1 only</label>
  <span id="shapes-count" style="font-family:var(--mono);font-size:.75rem;
        color:var(--muted);white-space:nowrap"></span>
</div>

<div class="shapes-layout">
  <div class="shapes-box">
    <h2>Relations</h2>
    <p style="margin:0 0 .4rem"><a href="#" onclick="return false" id="shapes-all">all</a> · <a href="#" onclick="return false" id="shapes-none">none</a></p>
    <div id="shapes-rels"></div>
  </div>
  <div id="shapes-wrap">
    <div id="shapes-canvas"><svg></svg></div>
    <div class="shapes-zoom">
      <button type="button" id="shapes-zin" title="Zoom in" aria-label="Zoom in">+</button>
      <button type="button" id="shapes-zout" title="Zoom out" aria-label="Zoom out">&minus;</button>
      <button type="button" id="shapes-fit" title="Fit the whole graph" aria-label="Fit the whole graph">&#x2922;</button>
    </div>
  </div>
  <div class="shapes-box" id="shapes-panel"><p class="meta">Click a class to list its shapes.</p></div>
</div>
</div>
<script src="https://cdn.jsdelivr.net/npm/d3@7" onerror="document.getElementById('shapes-canvas').innerHTML='<p style=&quot;padding:1rem;color:var(--muted)&quot;>The graph library (d3) could not be loaded: reload the page.</p>'"></script>
<script>{script}</script>
"""


def render_shapes(graph: dict, n_shapes: int) -> str:
    body = f"""
<div style="margin-top:3rem; margin-bottom:3rem">
  <p class="section-label">
    The Ontology
  </p>
  <h1>Shapes</h1>
  <p style="margin-top:.75rem;color:var(--muted);font-size:.95rem;max-width:560px">
    The constraints that models built with the ontology must satisfy, drawn as the
    classes they constrain and the relations between them. A solid link needs at
    least one value, a dashed link documents a relation without requiring it.
    A grey link with a hollow arrow is a subClassOf: the subclass is bound by the
    shapes of its parent.<br><br>
    {n_shapes} shapes &nbsp;·&nbsp;
    {len(graph["nodes"])} classes &nbsp;·&nbsp;
    {len(graph["edges"])} links.
  </p>
  <p style="margin-top:.75rem;color:var(--muted);font-size:.95rem;max-width:560px">
    For validation, download
    <a href="{SITE_ROOT}/shapes/3se-shapes.ttl">3se-shapes.ttl</a> (the shapes) and
    <a href="{SITE_ROOT}/shapes/3se-vocabulary.ttl">3se-vocabulary.ttl</a> (the terms, the properties and the class hierarchy).
  </p>
</div>

{shapes_widget(graph)}
"""
    return html_shell("Shapes", body,
                      description="Graph of the SHACL shapes declared in the 3SE ontology terms.")


def render_listing(heading: str, subtitle: str, entries: list[dict],
                   dir_name: str, breadcrumb_label: str) -> str:
    items = ""
    for e in entries:
        stem = e["_stem"]
        status = e.get("status", "")
        badge = ""
        _, b_label, b_color = resolve_status(e)
        if b_label:
            badge = (f'<span class="badge" style="color:{b_color};border-color:{b_color}'
                     f';margin-left:.5rem;font-size:.65rem">{b_label}</span>')
        desc = e.get("description", "")[:120]
        if len(e.get("description", "")) > 120:
            desc += "…"
        items += f"""
        <li>
          <span class="entry-title">
            <a href="{SITE_ROOT}/{dir_name}/{stem}/">{e.get("title", stem)}</a>
            {badge}
          </span>
          {'<p class="entry-desc">' + desc + '</p>' if desc else ''}
        </li>"""

    body = f"""
<nav class="breadcrumb">
  <a href="{SITE_ROOT}/">Index</a>
  <span>/</span>
  <span>{breadcrumb_label}</span>
</nav>

<div style="margin-bottom:2.5rem">
  <h1>{heading}</h1>
  <p style="margin-top:.5rem;color:var(--muted);font-size:.92rem">{subtitle}</p>
</div>

<ul class="entry-list">{items}</ul>
"""
    return html_shell(heading, body, description=subtitle)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> int:
    parser = argparse.ArgumentParser(description="Generate the 3SE ontology static site.")
    parser.add_argument(
        "--output-dir", default="_site",
        help="Directory to write the generated site into (default: _site).",
    )
    parser.add_argument(
        "--base-path", default="/3se-onto",
        help="Root-relative path prefix for all internal browsing links "
             "(default: /3se-onto). A release build passes e.g. /3se-onto/1-0 "
             "so the resulting snapshot is self-contained.",
    )
    parser.add_argument(
        "--version", default=None,
        help="Release version label (e.g. '1.0') for an archived snapshot build. "
             "Adds an archived-release banner to every page. @id identifiers are "
             "never affected by this — they stay on the permanent, unversioned "
             "base IRIs regardless of this flag.",
    )
    parser.add_argument(
        "--versions", default="",
        help="Comma-separated list of all published release versions in dot form "
             "(e.g. '1.0,1.1'), used to populate the version-switcher dropdown on "
             "every page. Pass the same full list to both the latest build and "
             "each versioned build so their dropdowns agree.",
    )
    args = parser.parse_args()

    global SITE_DIR, SITE_ROOT, VERSION_LABEL, KNOWN_VERSIONS
    SITE_DIR = Path(args.output_dir)
    SITE_ROOT = args.base_path.rstrip("/") or "/3se-onto"
    VERSION_LABEL = args.version
    KNOWN_VERSIONS = [v.strip() for v in args.versions.split(",") if v.strip()]

    terms = load_directory(TERMS_DIR)
    references = load_directory(REFERENCES_DIR)
    properties = load_directory(PROPERTIES_DIR)
    domains = load_directory(DOMAINS_DIR)
    ref_index = build_reference_index(references)
    superclass_index = build_superclass_index(terms)
    represents_index = build_represents_index(terms)
    allocated_by_index = build_allocated_by_index(terms)
    hosted_by_index = build_hosted_by_index(terms)
    bounds_index = build_bounds_index(terms)
    component_of_index = build_component_of_index(terms)
    evaluated_by_index = build_evaluated_by_index(terms)
    validated_by_index = build_validated_by_index(terms)
    fired_by_index = build_fired_by_index(terms)
    has_variant_index = build_has_variant_index(terms)
    shaped_by_index = build_shaped_by_index(terms)
    activated_by_index = build_activated_by_index(terms)
    framed_by_index = build_framed_by_index(terms)
    triggered_by_index = build_triggered_by_index(terms)
    elicited_by_index = build_elicited_by_index(terms)
    involved_in_index = build_involved_in_index(terms)
    characterized_by_index = build_characterized_by_index(terms)
    denoted_by_index = build_denoted_by_index(terms)
    instantiates_index = build_instantiates_index(terms)
    elaborated_by_index = build_elaborated_by_index(terms)
    expressed_by_index = build_expressed_by_index(terms)
    responsible_role_index = build_responsible_role_index(terms)
    accountable_role_index = build_accountable_role_index(terms)
    supporting_role_index = build_supporting_role_index(terms)
    terms_index = build_terms_index(terms)
    referenced_terms_index = build_referenced_terms_index(terms, properties)
    skos_match_inverse_index = build_skos_match_inverse_index(terms)

    se3_terms, other_terms = split_terms(terms)
    se3_properties, other_properties = split_properties(properties)

    # Rebuild _site/
    if SITE_DIR.exists():
        shutil.rmtree(SITE_DIR)
    SITE_DIR.mkdir(parents=True)
    (SITE_DIR / "terms").mkdir()
    (SITE_DIR / "references").mkdir()
    (SITE_DIR / "properties").mkdir()
    (SITE_DIR / "domains").mkdir()

    # SHACL files that models are validated against (scripts/generate_shacl.py)
    shapes_data = generate_shacl.shape_graph_data(terms, SITE_ROOT)
    n_shapes, n_links = generate_shacl.build(SITE_DIR / "shapes", TERMS_DIR)
    print(f"  {n_shapes} shape(s), {n_links} subclass link(s) -> {SITE_DIR / 'shapes'}")
    (SITE_DIR / "shapes" / "index.html").write_text(
        render_shapes(shapes_data, n_shapes),
        encoding="utf-8",
    )

    # Index
    (SITE_DIR / "index.html").write_text(
        render_index(se3_terms, other_terms, references,
                     se3_properties, other_properties, domains), encoding="utf-8"
    )

    # Domains listing
    (SITE_DIR / "domains" / "index.html").write_text(
        render_listing(
            "Domains",
            f"{len(domains)} 3SE evaluation domains.",
            domains, "domains", "Domains"
        ), encoding="utf-8"
    )

    # Terms listing
    (SITE_DIR / "terms" / "index.html").write_text(
        render_listing(
            "Terms",
            f"{len(se3_terms)} 3SE terms and {len(other_terms)} external terms.",
            terms, "terms", "Terms"
        ), encoding="utf-8"
    )

    # References listing
    (SITE_DIR / "references" / "index.html").write_text(
        render_listing(
            "References",
            f"{len(references)} bibliographic references.",
            references, "references", "References"
        ), encoding="utf-8"
    )

    # Properties listing
    (SITE_DIR / "properties" / "index.html").write_text(
        render_listing(
            "Properties",
            f"{len(se3_properties)} 3SE properties"
            + (f" and {len(other_properties)} external properties." if other_properties
               else "."),
            properties, "properties", "Properties"
        ), encoding="utf-8"
    )

    # Individual term pages
    for term in terms:
        stem = term["_stem"]
        out_dir = SITE_DIR / "terms" / stem
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "index.html").write_text(
            render_term_page(term, ref_index, superclass_index, terms_index,
                             represents_index, allocated_by_index,
                             evaluated_by_index, fired_by_index,
                             has_variant_index, hosted_by_index,
                             bounds_index,
                             component_of_index,
                             skos_match_inverse_index,
                             shaped_by_index,
                             activated_by_index,
                             framed_by_index,
                             triggered_by_index,
                             elicited_by_index,
                             involved_in_index,
                             characterized_by_index,
                             denoted_by_index,
                             instantiates_index,
                             responsible_role_index,
                             accountable_role_index,
                             supporting_role_index,
                             elaborated_by_index,
                             expressed_by_index, shapes_data, validated_by_index=validated_by_index), encoding="utf-8"
        )
        (out_dir / "index.jsonld").write_text(
            json.dumps(clean_jsonld(term), indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8"
        )

    # Individual reference pages
    for ref in references:
        stem = ref["_stem"]
        out_dir = SITE_DIR / "references" / stem
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "index.html").write_text(
            render_reference_page(ref, referenced_terms_index, terms_index), encoding="utf-8"
        )
        (out_dir / "index.jsonld").write_text(
            json.dumps(clean_jsonld(ref), indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8"
        )

    # Individual property pages
    for prop in properties:
        stem = prop["_stem"]
        out_dir = SITE_DIR / "properties" / stem
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "index.html").write_text(
            render_property_page(prop, ref_index), encoding="utf-8"
        )
        (out_dir / "index.jsonld").write_text(
            json.dumps(clean_jsonld(prop), indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8"
        )

    # Individual domain pages
    for domain in domains:
        stem = domain["_stem"]
        out_dir = SITE_DIR / "domains" / stem
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "index.html").write_text(
            render_domain_page(domain, terms_index), encoding="utf-8"
        )
        (out_dir / "index.jsonld").write_text(
            json.dumps(clean_jsonld(domain), indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8"
        )

    print(
        f"✅ Site generated in {SITE_DIR}/ "
        f"({len(domains)} 3SE domains, "
        f"{len(se3_terms)} 3SE terms, {len(other_terms)} other terms, "
        f"{len(references)} references, "
        f"{len(se3_properties)} 3SE properties, {len(other_properties)} other properties)."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())

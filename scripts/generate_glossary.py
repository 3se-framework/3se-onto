#!/usr/bin/env python3
# Generates glossary.md from the terms/, references/ and properties/ directories.
# Intended to be called by the GitHub Actions workflow generate_glossary.yml.
#
# Output structure:
#   - Header with generation timestamp
#   - Terms section: alphabetically sorted, with all available fields
#   - References section: alphabetically sorted, with all available fields
#   - Properties section: alphabetically sorted, with all available fields

import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

TERMS_DIR = Path("terms")
REFERENCES_DIR = Path("references")
PROPERTIES_DIR = Path("properties")
DOMAINS_DIR = Path("domains")
OUTPUT_FILE = Path("glossary.md")

REFERENCE_BASE_IRI = "https://www.3se.info/3se-onto/references/"
TERM_BASE_IRI = "https://www.3se.info/3se-onto/terms/"
PROPERTY_BASE_IRI = "https://www.3se.info/3se-onto/properties/"
DOMAIN_BASE_IRI = "https://www.3se.info/3se-onto/domains/"

# Human-readable labels for bibo: types
BIBO_TYPE_LABELS: dict[str, str] = {
    "bibo:AcademicArticle": "Academic Article",
    "bibo:Article": "Article",
    "bibo:AudioDocument": "Audio Document",
    "bibo:AudioVisualDocument": "Audiovisual Document",
    "bibo:Book": "Book",
    "bibo:BookSection": "Book Section",
    "bibo:Chapter": "Chapter",
    "bibo:Collection": "Collection",
    "bibo:CollectedDocument": "Collected Document",
    "bibo:Conference": "Conference",
    "bibo:Document": "Document",
    "bibo:EditedBook": "Edited Book",
    "bibo:Image": "Image",
    "bibo:Issue": "Issue",
    "bibo:Journal": "Journal",
    "bibo:LegalCaseDocument": "Legal Case Document",
    "bibo:LegalDocument": "Legal Document",
    "bibo:Legislation": "Legislation",
    "bibo:Manuscript": "Manuscript",
    "bibo:Map": "Map",
    "bibo:MultiVolumeBook": "Multi-Volume Book",
    "bibo:Newspaper": "Newspaper",
    "bibo:Note": "Note",
    "bibo:Patent": "Patent",
    "bibo:Periodical": "Periodical",
    "bibo:Proceedings": "Proceedings",
    "bibo:ReferenceSource": "Reference Source",
    "bibo:Report": "Report",
    "bibo:Series": "Series",
    "bibo:Slideshow": "Slideshow",
    "bibo:Standard": "Standard",
    "bibo:Statute": "Statute",
    "bibo:TechnicalDocument": "Technical Document",
    "bibo:Thesis": "Thesis",
    "bibo:Webpage": "Webpage",
    "bibo:Website": "Website",
}

# 3SE editorial status — used on term and property entries (plain string values)
TERM_STATUS_BADGES: dict[str, str] = {
    "draft": "![draft](https://img.shields.io/badge/status-draft-lightgrey)",
    "under review": "![under review](https://img.shields.io/badge/status-under%20review-yellow)",
    "reviewed": "![reviewed](https://img.shields.io/badge/status-reviewed-blue)",
    "under approval": "![under approval](https://img.shields.io/badge/status-under%20approval-orange)",
    "approved": "![approved](https://img.shields.io/badge/status-approved-green)",
    "standard": "![standard](https://img.shields.io/badge/status-standard-brightgreen)",
}

# BIBO publication status — used on reference entries (bibo: CURIE values)
BIBO_STATUS_BADGES: dict[str, str] = {
    "bibo:draft": "![draft](https://img.shields.io/badge/status-draft-lightgrey)",
    "bibo:forthcoming": "![forthcoming](https://img.shields.io/badge/status-forthcoming-yellow)",
    "bibo:peerReviewed": "![peer reviewed](https://img.shields.io/badge/status-peer%20reviewed-blue)",
    "bibo:published": "![published](https://img.shields.io/badge/status-published-brightgreen)",
    "bibo:rejected": "![rejected](https://img.shields.io/badge/status-rejected-red)",
    "bibo:unpublished": "![unpublished](https://img.shields.io/badge/status-unpublished-lightgrey)",
}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def load_json(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        print(f"  warning: could not load {path}, skipping.", file=sys.stderr)
        return None


def load_directory(directory: Path) -> list[dict]:
    """Load and return all valid JSON entries from a directory, sorted by title."""
    if not directory.exists():
        return []
    entries = []
    for file_path in sorted(directory.glob("*.json")):
        data = load_json(file_path)
        if data is not None:
            entries.append(data)
    return sorted(entries, key=lambda e: e.get("title", "").lower())


def agent_names(agent_field) -> list[str]:
    """Extract display names from an agentOrList field."""
    if not agent_field:
        return []
    if isinstance(agent_field, dict):
        agent_field = [agent_field]
    return [a.get("name", "") for a in agent_field if isinstance(a, dict) and a.get("name")]


def uri_to_anchor(uri: str) -> str:
    """Convert a full @id URI to the fragment used in the References section anchor."""
    # Strip trailing slash then take the last path segment
    return uri.rstrip("/").rsplit("/", 1)[-1]


def title_to_anchor(title: str) -> str:
    """
    Convert a heading title to a GitHub Markdown anchor fragment.
    GitHub's algorithm: lowercase, strip everything that is not a unicode
    word character (letter/digit/underscore), space, or hyphen, then replace
    spaces with hyphens. Consecutive hyphens are NOT collapsed — ' - '
    (space-hyphen-space) correctly produces '---'.
    """
    anchor = title.lower()
    anchor = re.sub(r"[^\w\s\-]", "", anchor)
    anchor = anchor.replace(" ", "-")
    return anchor


def bibo_type_label(type_field) -> str:
    """Return a human-readable label for a bibo: type value or list."""
    if not type_field:
        return ""
    types = [type_field] if isinstance(type_field, str) else type_field
    # Pick the most specific bibo: type (skip bibo:Document if others present)
    bibo_types = [t for t in types if t.startswith("bibo:")]
    if not bibo_types:
        return ""
    specific = [t for t in bibo_types if t != "bibo:Document"] or bibo_types
    return BIBO_TYPE_LABELS.get(specific[0], specific[0].replace("bibo:", ""))


def md_inline_code(value: str) -> str:
    return f"`{value}`"


def split_terms(terms: list[dict]) -> tuple[list[dict], list[dict]]:
    """Split terms into 3SE-defined terms and other (external) terms.
    A term is considered a 3SE term if its title ends with '- 3SE'.
    """
    se3_terms = [t for t in terms if t.get("title", "").endswith("- 3SE")]
    other_terms = [t for t in terms if not t.get("title", "").endswith("- 3SE")]
    return se3_terms, other_terms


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


def build_reference_index(references: list[dict]) -> dict[str, dict]:
    """Build a mapping from @id URI → reference entry for fast lookup."""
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
    as their isRepresentedBy target. Used to compute the inverse 'represents'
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


BREAKDOWN_STEM_RE = re.compile(r"-breakdown-structure-3se(?:-[0-9a-f]{16})?$")


def is_breakdown_structure(term: dict) -> bool:
    """Return True if this term is a breakdown structure term."""
    term_id = term.get("@id", "")
    stem = term_id.rstrip("/").rsplit("/", 1)[-1]
    return bool(BREAKDOWN_STEM_RE.search(stem))


def render_breakdown_diagram_md(term: dict, terms_index: dict[str, dict],
                                represents_index: dict[str, list[dict]] | None = None) -> list[str]:
    """
    Render a breakdown structure Mermaid diagram as Markdown lines.
    Returns a fenced mermaid code block, or empty list if not applicable.

    Mirrors render_breakdown_diagram in generate_site.py:
    - Primary pass: isComposedOf / isRepresentedBy / allocates / canBe / represents (inverse)
    - Secondary pass: subClassOf / exposes / allocates-to-registered, run after the
      primary pass so that registered_uris is complete. Covers both terms that only
      carry subClassOf/exposes (e.g. system-feature) and target-only nodes that carry
      further allocates relations (e.g. activity).
    """
    if not is_breakdown_structure(term):
        return []

    related_uris = term.get("related", [])
    if isinstance(related_uris, str):
        related_uris = [related_uris]
    if not related_uris:
        return []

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

    edges: list[tuple[str, str, str]] = []

    # Primary pass: structural relations declared directly on each related term
    for rel_uri in related_uris:
        rel_term = terms_index.get(rel_uri)
        if rel_term is None:
            continue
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
        return []

    # Deduplicate edges
    edges = list(dict.fromkeys(edges))

    # Deduplicate nodes by label (case-insensitive)
    label_to_primary: dict[str, str] = {}
    uri_remap: dict[str, str] = {}
    for uri in list(node_ids.keys()):
        lbl_lower = node_labels.get(uri, "").lower()
        if lbl_lower in label_to_primary:
            uri_remap[uri] = label_to_primary[lbl_lower]
        else:
            label_to_primary[lbl_lower] = uri
    if uri_remap:
        edges = [(uri_remap.get(s, s), rel, uri_remap.get(o, o)) for s, rel, o in edges]
        edges = list(dict.fromkeys(edges))
        for uri in uri_remap:
            node_ids.pop(uri, None)
            node_labels.pop(uri, None)

    mermaid_lines = ["```mermaid", "graph TD"]
    for uri, nid in node_ids.items():
        lbl = node_labels.get(uri, nid).replace('"', "'")
        mermaid_lines.append(f'    {nid}["{lbl}"]')
    mermaid_lines.append("")
    for subj_uri, rel, obj_uri in edges:
        s, o = node_id(subj_uri), node_id(obj_uri)
        if rel == "composition":
            mermaid_lines.append(f"    {s} -->|composed of| {o}")
        elif rel == "representation":
            mermaid_lines.append(f"    {s} -.->|represented by| {o}")
        elif rel == "allocation":
            mermaid_lines.append(f"    {s} -.->|allocates| {o}")
        elif rel == "subclassof":
            mermaid_lines.append(f"    {s} -->|subclass of| {o}")
        elif rel == "exposes":
            mermaid_lines.append(f"    {s} -.->|exposes| {o}")
        else:
            mermaid_lines.append(f"    {s} -.->|can be| {o}")
    mermaid_lines.append("```")

    return ["**Structure**", ""] + mermaid_lines + [""]


ANALYSIS_BASE_URI = "https://www.3se.info/3se-onto/terms/analysis-3se-069b5a9129c37ebe"
ROLE_BASE_URI = "https://www.3se.info/3se-onto/terms/role-3se-069c451bef157773"
BREAKDOWN_BASE_URI = "https://www.3se.info/3se-onto/terms/breakdown-structure-3se-069d166fa9037b67"
CONCEPTUAL_MODEL_BASE_URI = "https://www.3se.info/3se-onto/terms/conceptual-model-3se-069d3d5560bf7635"


def is_analysis_subclass(term: dict) -> bool:
    """Return True if this term declares subClassOf analysis-3se."""
    subclass = term.get("subClassOf")
    if not subclass:
        return False
    uris = [subclass] if isinstance(subclass, str) else subclass
    return ANALYSIS_BASE_URI in uris


def render_analysis_allocates_diagram_md(term: dict,
                                         terms_index: dict[str, dict]) -> list[str]:
    """
    Render an Allocations Mermaid diagram for analysis terms as Markdown lines.
    Returns a fenced mermaid code block, or empty list if not applicable.

    Mirrors render_analysis_allocates_diagram in generate_site.py:
    - Primary pass: for each related term, collect its allocates targets.
    - Secondary pass: collect subClassOf edges using the union of related_uris
      and already-registered nodes, so terms carrying only subClassOf (and no
      allocates of their own) are still included when their parent is registered.

    Only rendered when the term is a direct subclass of analysis-3se.
    """
    if not is_analysis_subclass(term):
        return []

    related_uris = term.get("related", [])
    if isinstance(related_uris, str):
        related_uris = [related_uris]
    if not related_uris:
        return []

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

    # Primary pass: collect allocates edges from each related term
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
        return []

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

    # Deduplicate nodes by label (case-insensitive)
    label_to_primary: dict[str, str] = {}
    uri_remap: dict[str, str] = {}
    for uri in list(node_ids.keys()):
        lbl_lower = node_labels.get(uri, "").lower()
        if lbl_lower in label_to_primary:
            uri_remap[uri] = label_to_primary[lbl_lower]
        else:
            label_to_primary[lbl_lower] = uri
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

    mermaid_lines = ["```mermaid", "graph TD"]
    for uri, nid in node_ids.items():
        lbl = node_labels.get(uri, nid).replace('"', "'")
        mermaid_lines.append(f'    {nid}["{lbl}"]')
    mermaid_lines.append("")
    for subj_uri, obj_uri in allocates_edges:
        s, o = node_id(subj_uri), node_id(obj_uri)
        mermaid_lines.append(f"    {s} -.->|allocates| {o}")
    for child_uri, parent_uri in subclassof_edges:
        c, p = node_id(child_uri), node_id(parent_uri)
        mermaid_lines.append(f"    {c} -->|subclass of| {p}")
    mermaid_lines.append("```")

    return ["**Allocations**", ""] + mermaid_lines + [""]


def render_classification_diagram_md(
        term: dict,
        superclass_index: dict[str, list[dict]],
        terms_index: dict[str, dict]) -> list[str]:
    """
    Render a Classification Mermaid diagram as Markdown lines.
    Mirrors render_classification_diagram in generate_site.py.

    Traverses recursively upward (via subClassOf) and downward (via
    superclass_index). Only subclass-of edges are shown.

    Rendered for any term that has at least one subClassOf parent OR at least
    one direct subclass. Returns an empty list otherwise.
    """
    term_uri = term.get("@id", "")
    if not term_uri:
        return []

    parents = term.get("subClassOf", [])
    if isinstance(parents, str):
        parents = [parents]
    if not parents and not superclass_index.get(term_uri):
        return []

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

    edges: list[tuple[str, str]] = []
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
            node_id(uri); label_for(uri)
            node_id(parent_uri); label_for(parent_uri)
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
            node_id(child_uri); label_for(child_uri)
            node_id(uri); label_for(uri)
            edges.append((child_uri, uri))
            collect_down(child_uri)

    node_id(term_uri)
    label_for(term_uri)
    collect_up(term_uri)
    collect_down(term_uri)

    if not edges:
        return []

    edges = list(dict.fromkeys(edges))

    mermaid_lines = ["```mermaid", "graph TD"]
    for uri, nid in node_ids.items():
        lbl = label_for(uri).replace('"', "'")
        mermaid_lines.append(f'    {nid}["{lbl}"]')
    mermaid_lines.append("")
    for child_uri, parent_uri in edges:
        c, p = node_id(child_uri), node_id(parent_uri)
        mermaid_lines.append(f"    {c} -->|subclass of| {p}")
    mermaid_lines.append("```")

    return ["**Classification**", ""] + mermaid_lines + [""]


def render_term_allocates_diagram_md(
        term: dict,
        terms_index: dict[str, dict],
        allocated_by_index: dict[str, list[dict]] | None = None) -> list[str]:
    """
    Render an Allocations Mermaid diagram for the current term as Markdown lines.
    Mirrors render_term_allocates_diagram in generate_site.py.

    Traverses recursively:
    - Downward: term -.->|allocates| target, then each target's own allocates.
    - Upward:   allocator -.->|allocates| term (via allocated_by_index), then
                each allocator's own allocators.

    Suppressed for analysis subclasses (they use the analysis allocates diagram).
    Returns an empty list otherwise.
    """
    if is_analysis_subclass(term):
        return []

    term_uri = term.get("@id", "")
    if not term_uri:
        return []

    allocates_direct = term.get("allocates", [])
    if isinstance(allocates_direct, str):
        allocates_direct = [allocates_direct]
    allocated_by_direct = (allocated_by_index or {}).get(term_uri, [])

    if not allocates_direct and not allocated_by_direct:
        return []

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

    edges: list[tuple[str, str]] = []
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
            node_id(uri); label_for(uri)
            node_id(obj_uri); label_for(obj_uri)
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
            node_id(alloc_uri); label_for(alloc_uri)
            node_id(uri); label_for(uri)
            edges.append((alloc_uri, uri))
            collect_up(alloc_uri)

    node_id(term_uri)
    label_for(term_uri)
    collect_down(term_uri)
    collect_up(term_uri)

    if not edges:
        return []

    edges = list(dict.fromkeys(edges))

    mermaid_lines = ["```mermaid", "graph TD"]
    for uri, nid in node_ids.items():
        lbl = label_for(uri).replace('"', "'")
        mermaid_lines.append(f'    {nid}["{lbl}"]')
    mermaid_lines.append("")
    for alloc_uri, obj_uri in edges:
        a, o = node_id(alloc_uri), node_id(obj_uri)
        mermaid_lines.append(f"    {a} -.->|allocates| {o}")
    mermaid_lines.append("```")

    return ["**Allocations**", ""] + mermaid_lines + [""]


def render_architecture_diagram_md(
        term: dict,
        terms_index: dict[str, dict]) -> list[str]:
    """
    Render an Architecture Mermaid diagram for architecture terms as Markdown lines.
    Mirrors render_architecture_diagram in generate_site.py.

    Triggered when the term title contains 'architecture' (case-insensitive).
    Collects exposes / allocates / isComposedOf relations from each related term.
    Returns an empty list otherwise.
    """
    if "architecture" not in term.get("title", "").lower():
        return []

    term_uri = term.get("@id", "")
    if not term_uri:
        return []

    related_uris = term.get("related", [])
    if isinstance(related_uris, str):
        related_uris = [related_uris]
    if not related_uris:
        return []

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

    exposes_edges = []
    allocates_edges = []
    composed_edges = []

    for rel_uri in related_uris:
        rel_term = terms_index.get(rel_uri)
        if rel_term is None:
            continue

        exposes = rel_term.get("exposes") or []
        if isinstance(exposes, str):
            exposes = [exposes]
        for interface_uri in exposes:
            node_id(rel_uri); label_for(rel_uri)
            node_id(interface_uri); label_for(interface_uri)
            exposes_edges.append((rel_uri, interface_uri))
            iface_term = terms_index.get(interface_uri)
            if iface_term:
                iface_allocates = iface_term.get("allocates") or []
                if isinstance(iface_allocates, str):
                    iface_allocates = [iface_allocates]
                for alloc_uri in iface_allocates:
                    node_id(interface_uri); label_for(interface_uri)
                    node_id(alloc_uri); label_for(alloc_uri)
                    allocates_edges.append((interface_uri, alloc_uri))

        allocates = rel_term.get("allocates") or []
        if isinstance(allocates, str):
            allocates = [allocates]
        for alloc_uri in allocates:
            node_id(rel_uri); label_for(rel_uri)
            node_id(alloc_uri); label_for(alloc_uri)
            allocates_edges.append((rel_uri, alloc_uri))

        composed = rel_term.get("isComposedOf") or []
        if isinstance(composed, str):
            composed = [composed]
        for comp_uri in composed:
            node_id(rel_uri); label_for(rel_uri)
            node_id(comp_uri); label_for(comp_uri)
            composed_edges.append((rel_uri, comp_uri))

    if not exposes_edges and not allocates_edges and not composed_edges:
        return []

    exposes_edges = list(dict.fromkeys(exposes_edges))
    allocates_edges = list(dict.fromkeys(allocates_edges))
    composed_edges = list(dict.fromkeys(composed_edges))

    label_to_primary_uri: dict[str, str] = {}
    uri_remap: dict[str, str] = {}
    for uri in list(node_ids.keys()):
        lbl_lower = node_labels.get(uri, "").lower()
        if lbl_lower in label_to_primary_uri:
            uri_remap[uri] = label_to_primary_uri[lbl_lower]
        else:
            label_to_primary_uri[lbl_lower] = uri
    if uri_remap:
        exposes_edges = [(uri_remap.get(s, s), uri_remap.get(o, o)) for s, o in exposes_edges]
        allocates_edges = [(uri_remap.get(s, s), uri_remap.get(o, o)) for s, o in allocates_edges]
        composed_edges = [(uri_remap.get(s, s), uri_remap.get(o, o)) for s, o in composed_edges]
        exposes_edges = list(dict.fromkeys(exposes_edges))
        allocates_edges = list(dict.fromkeys(allocates_edges))
        composed_edges = list(dict.fromkeys(composed_edges))
        for uri in uri_remap:
            node_ids.pop(uri, None)
            node_labels.pop(uri, None)

    mermaid_lines = ["```mermaid", "graph TD"]
    for uri, nid in node_ids.items():
        lbl = label_for(uri).replace('"', "'")
        mermaid_lines.append(f'    {nid}["{lbl}"]')
    mermaid_lines.append("")
    for src_uri, comp_uri in composed_edges:
        s, c = node_id(src_uri), node_id(comp_uri)
        mermaid_lines.append(f"    {s} -->|composed of| {c}")
    for src_uri, iface_uri in exposes_edges:
        s, i = node_id(src_uri), node_id(iface_uri)
        mermaid_lines.append(f"    {s} -.->|exposes| {i}")
    for src_uri, alloc_uri in allocates_edges:
        s, a = node_id(src_uri), node_id(alloc_uri)
        mermaid_lines.append(f"    {s} -.->|allocates| {a}")
    mermaid_lines.append("```")

    return ["**Architecture**", ""] + mermaid_lines + [""]


def render_role_analysis_matrix_md(
        term: dict,
        superclass_index: dict[str, list[dict]]) -> list[str]:
    """
    Render a responsibility matrix as Markdown lines.
    Mirrors render_role_analysis_matrix in generate_site.py.

    Triggered for Role - 3SE, Analysis - 3SE, Breakdown structure - 3SE,
    and Conceptual model - 3SE pages.
    """
    term_id = term.get("@id", "")
    title = term.get("title", "")

    is_role_page = title.startswith("Role - 3SE")
    is_analysis_page = title.startswith("Analysis - 3SE")
    is_breakdown_page = title.startswith("Breakdown structure - 3SE")
    is_model_page = title.startswith("Conceptual model - 3SE")

    if not (is_role_page or is_analysis_page or is_breakdown_page or is_model_page):
        return []

    if is_role_page:
        child_roles = superclass_index.get(term_id, [])
    else:
        child_roles = superclass_index.get(ROLE_BASE_URI, [])
    if not child_roles:
        return []
    child_roles = sorted(child_roles, key=lambda t: t.get("title", ""))

    if is_analysis_page:
        child_analyses = superclass_index.get(term_id, [])
    else:
        child_analyses = superclass_index.get(ANALYSIS_BASE_URI, [])
    child_analyses = sorted(child_analyses or [], key=lambda t: t.get("title", ""))

    if is_breakdown_page:
        child_breakdowns = superclass_index.get(term_id, [])
    else:
        child_breakdowns = superclass_index.get(BREAKDOWN_BASE_URI, [])
    child_breakdowns = sorted(child_breakdowns or [], key=lambda t: t.get("title", ""))

    if is_model_page:
        child_models = superclass_index.get(term_id, [])
    else:
        child_models = superclass_index.get(CONCEPTUAL_MODEL_BASE_URI, [])
    child_models = sorted(child_models or [], key=lambda t: t.get("title", ""))

    if is_role_page and not child_analyses and not child_breakdowns and not child_models:
        return []
    if is_analysis_page and not child_analyses:
        return []
    if is_breakdown_page and not child_breakdowns:
        return []
    if is_model_page and not child_models:
        return []

    def short_label(t: str) -> str:
        return t.split(" - ")[0].strip()

    def cell_val(role: dict, col_uri: str) -> str:
        if col_uri in role.get("isResponsibleFor", []):
            return "R"
        if col_uri in role.get("isAccountableFor", []):
            return "A"
        if col_uri in role.get("isSupporting", []):
            return "S"
        return "-"

    def build_role_matrix(col_entries: list[dict]) -> list[str]:
        col_uris = [c.get("@id", "") for c in col_entries]
        col_names = [short_label(c.get("title", "")) for c in col_entries]
        header = "| Role | " + " | ".join(col_names) + " |"
        sep = "|---|" + "|".join(["---"] * len(col_names)) + "|"
        rows = [header, sep]
        for role in child_roles:
            role_uri = role.get("@id", "")
            role_name = short_label(role.get("title", ""))
            cells = " | ".join(cell_val(role, cu) for cu in col_uris)
            rows.append(f"| [{role_name}]({role_uri}) | {cells} |")
        return rows

    def build_row_matrix(row_entries: list[dict], row_label: str) -> list[str]:
        role_uris = [r.get("@id", "") for r in child_roles]
        role_names = [short_label(r.get("title", "")) for r in child_roles]
        header = f"| {row_label} | " + " | ".join(role_names) + " |"
        sep = "|---|" + "|".join(["---"] * len(role_names)) + "|"
        rows = [header, sep]
        for entry in row_entries:
            entry_uri = entry.get("@id", "")
            entry_name = short_label(entry.get("title", ""))
            cells = " | ".join(
                cell_val(role, entry_uri) for role in child_roles
            )
            rows.append(f"| [{entry_name}]({entry_uri}) | {cells} |")
        return rows

    if is_role_page:
        matrix_title = "**Role x Analysis / Breakdown structure / Model responsibility matrix**"
        all_cols = child_analyses + child_breakdowns + child_models
        table_lines = build_role_matrix(all_cols)
    elif is_analysis_page:
        matrix_title = "**Analysis x Role responsibility matrix**"
        table_lines = build_row_matrix(child_analyses, "Analysis")
    elif is_breakdown_page:
        matrix_title = "**Breakdown structure x Role responsibility matrix**"
        table_lines = build_row_matrix(child_breakdowns, "Breakdown structure")
    else:
        matrix_title = "**Model x Role responsibility matrix**"
        table_lines = build_row_matrix(child_models, "Model")

    legend = "*R: responsible · A: accountable · S: supporting · -: none*"
    return [matrix_title, ""] + table_lines + ["", legend, ""]


def render_variability_diagram_md(term: dict,
                                  terms_index: dict[str, dict]) -> list[str]:
    """
    Render a Variability Mermaid diagram for variant terms as Markdown lines.
    Returns a fenced mermaid code block, or empty list if not applicable.

    Triggered when the term has an 'isVariantOf' field. The diagram follows:
      - isVariantOf edges: variant → base concept
      - allocates edges: variant → allocated concepts (recursively)
      - For each allocated concept, its own isVariantOf edge (if any)
    """
    if not term.get("isVariantOf"):
        return []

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
        return []

    isvariantof_edges = list(dict.fromkeys(isvariantof_edges))
    allocates_edges = list(dict.fromkeys(allocates_edges))

    mermaid_lines = ["```mermaid", "graph TD"]
    for uri, nid in node_ids.items():
        lbl = label_for(uri).replace('"', "'")
        mermaid_lines.append(f'    {nid}["{lbl}"]')
    mermaid_lines.append("")
    for subj_uri, obj_uri in isvariantof_edges:
        s, o = node_id(subj_uri), node_id(obj_uri)
        mermaid_lines.append(f"    {s} -.->|variant of| {o}")
    for subj_uri, obj_uri in allocates_edges:
        s, o = node_id(subj_uri), node_id(obj_uri)
        mermaid_lines.append(f"    {s} -.->|allocates| {o}")
    mermaid_lines.append("```")

    return ["**Variability**", ""] + mermaid_lines + [""]


# ---------------------------------------------------------------------------
# Term rendering
# ---------------------------------------------------------------------------

def render_term(term: dict, ref_index: dict[str, dict],
                superclass_index: dict[str, list[dict]] | None = None,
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
                validated_by_index: dict[str, list[dict]] | None = None) -> list[str]:
    lines: list[str] = []

    title = term.get("title", "*(untitled)*")
    status = term.get("status", "")
    deprecated = term.get("deprecated", False)

    # Heading
    heading = f"### {title}"
    if deprecated:
        heading += " *(deprecated)*"
    lines.append(heading)
    lines.append("")

    # Status badge
    if status and status in TERM_STATUS_BADGES:
        lines.append(TERM_STATUS_BADGES[status])
        lines.append("")

    # Definition
    if description := term.get("description"):
        lines.append(f"> {description}")
        lines.append("")

    # Scope note
    if notes := term.get("notes"):
        lines.append(notes)
        lines.append("")

    # Aliases
    if aliases := term.get("aliases"):
        lines.append(f"**Aliases:** {', '.join(f'*{a}*' for a in aliases)}")
        lines.append("")

    # Superseded by
    if superseded_by := term.get("superseded_by"):
        anchor = uri_to_anchor(superseded_by)
        lines.append(f"**Superseded by:** [{anchor}]({superseded_by})")
        lines.append("")

    # Hierarchical relations
    relation_rows: list[tuple[str, str]] = []
    for field, label in [
        ("broader", "Broader"),
        ("narrower", "Narrower"),
        ("related", "Related"),
    ]:
        items = term.get(field, [])
        if not items:
            continue
        links = []
        for item in items:
            uri = item if isinstance(item, str) else item.get("@id", "")
            display = (
                          item.get("prefLabel") if isinstance(item, dict) else None
                      ) or uri_to_anchor(uri)
            links.append(f"[{display}]({uri})")
        relation_rows.append((label, ", ".join(links)))

    # BFO subclass relation
    subclass = term.get("subClassOf")
    if subclass:
        uris = [subclass] if isinstance(subclass, str) else subclass
        links = [f"[{uri_to_anchor(uri)}]({uri})" for uri in uris]
        relation_rows.append(("Subclass of", ", ".join(links)))

    # superClassOf (computed inverse)
    if superclass_index:
        term_id = term.get("@id", "")
        subclasses = superclass_index.get(term_id, [])
        if subclasses:
            links = [
                f"[{uri_to_anchor(t.get('@id', ''))}]({t.get('@id', '')})"
                for t in subclasses
            ]
            relation_rows.append(("Superclass of", ", ".join(links)))

    # Represents (computed inverse of isRepresentedBy)
    if represents_index:
        term_id = term.get("@id", "")
        represented_terms = represents_index.get(term_id, [])
        if represented_terms:
            links = [
                f"[{uri_to_anchor(t.get('@id', ''))}]({t.get('@id', '')})"
                for t in represented_terms
            ]
            relation_rows.append(("Represents", ", ".join(links)))

    # Mapping relations (SKOS — cross-vocabulary alignment, non-BFO)
    for field, label in [
        ("exactMatch", "Exact match"),
        ("closeMatch", "Close match"),
        ("broadMatch", "Broad match"),
        ("narrowMatch", "Narrow match"),
        ("relatedMatch", "Related match"),
    ]:
        items = term.get(field, [])
        if not items:
            continue
        links = [f"[{uri_to_anchor(uri)}]({uri})" for uri in items]
        relation_rows.append((label, ", ".join(links)))

    # Inverse SKOS matches (navigation from standard term back to 3SE term)
    if skos_match_inverse_index:
        term_id = term.get("@id", "")
        inv = skos_match_inverse_index.get(term_id, {})
        for prop, label in [
            ("exactMatch", "Exact match of"),
            ("closeMatch", "Close match of"),
            ("broadMatch", "Broad match of"),
            ("narrowMatch", "Narrow match of"),
            ("relatedMatch", "Related match of"),
        ]:
            src_terms = inv.get(prop, [])
            if src_terms:
                links = [
                    f"[{uri_to_anchor(t.get('@id', ''))}]({t.get('@id', '')})"
                    for t in src_terms
                ]
                relation_rows.append((label, ", ".join(links)))

    # Breakdown structure constituent relations
    for field, label in [
        ("isComposedOf", "Composed of"),
        ("isRepresentedBy", "Represented by"),
        ("allocates", "Allocates"),
        ("canBe", "Can be"),
        ("hosts", "Hosts"),
        ("isBoundedBy", "Bounded by"),
        ("exposes", "Exposes"),
        ("produces", "Produces"),
        ("consumes", "Consumes"),
        ("conveys", "Conveys"),
        ("evaluates", "Evaluates"),
        ("validates", "Validates"),
        ("fires", "Fires"),
        ("isVariantOf", "Variant of"),
        ("shapes", "Shapes"),
        ("activates", "Activates"),
        ("frames", "Frames"),
        ("triggers", "Triggers"),
        ("elicits", "Elicits"),
        ("involves", "Involves"),
        ("characterizes", "Characterizes"),
        ("denotes", "Denotes"),
        ("isInstantiatedBy", "Instantiated by"),
        ("elaborates", "Elaborates"),
        ("expresses", "Expresses"),
    ]:
        items = term.get(field, [])
        if not items:
            continue
        if isinstance(items, str):
            items = [items]
        links = [f"[{uri_to_anchor(uri)}]({uri})" for uri in items]
        relation_rows.append((label, ", ".join(links)))

    # Allocated by (computed inverse of allocates)
    if allocated_by_index:
        term_id = term.get("@id", "")
        allocating_terms = allocated_by_index.get(term_id, [])
        if allocating_terms:
            links = [
                f"[{uri_to_anchor(t.get('@id', ''))}]({t.get('@id', '')})"
                for t in allocating_terms
            ]
            relation_rows.append(("Allocated by", ", ".join(links)))

    # Hosted by (computed inverse of hosts)
    if hosted_by_index:
        term_id = term.get("@id", "")
        hosting_terms = hosted_by_index.get(term_id, [])
        if hosting_terms:
            links = [
                f"[{uri_to_anchor(t.get('@id', ''))}]({t.get('@id', '')})"
                for t in hosting_terms
            ]
            relation_rows.append(("Hosted by", ", ".join(links)))

    # Bounds (computed inverse of isBoundedBy)
    if bounds_index:
        term_id = term.get("@id", "")
        bounded_terms = bounds_index.get(term_id, [])
        if bounded_terms:
            links = [
                f"[{uri_to_anchor(t.get('@id', ''))}]({t.get('@id', '')})"
                for t in bounded_terms
            ]
            relation_rows.append(("Bounds", ", ".join(links)))

    # Component of (computed inverse of isComposedOf)
    if component_of_index:
        term_id = term.get("@id", "")
        composing_terms = component_of_index.get(term_id, [])
        if composing_terms:
            links = [
                f"[{uri_to_anchor(t.get('@id', ''))}]({t.get('@id', '')})"
                for t in composing_terms
            ]
            relation_rows.append(("Component of", ", ".join(links)))

    # Evaluated by (computed inverse of evaluates)
    if evaluated_by_index:
        term_id = term.get("@id", "")
        evaluating_terms = evaluated_by_index.get(term_id, [])
        if evaluating_terms:
            links = [
                f"[{uri_to_anchor(t.get('@id', ''))}]({t.get('@id', '')})"
                for t in evaluating_terms
            ]
            relation_rows.append(("Evaluated by", ", ".join(links)))

    # Validated by (computed inverse of validates)
    if validated_by_index:
        term_id = term.get("@id", "")
        validating_terms = validated_by_index.get(term_id, [])
        if validating_terms:
            links = [
                f"[{uri_to_anchor(t.get('@id', ''))}]({t.get('@id', '')})"
                for t in validating_terms
            ]
            relation_rows.append(("Validated by", ", ".join(links)))

    # Fired by (computed inverse of fires)
    if fired_by_index:
        term_id = term.get("@id", "")
        firing_terms = fired_by_index.get(term_id, [])
        if firing_terms:
            links = [
                f"[{uri_to_anchor(t.get('@id', ''))}]({t.get('@id', '')})"
                for t in firing_terms
            ]
            relation_rows.append(("Fired by", ", ".join(links)))

    # Has variant (computed inverse of isVariantOf)
    if has_variant_index:
        term_id = term.get("@id", "")
        variant_terms = has_variant_index.get(term_id, [])
        if variant_terms:
            links = [
                f"[{uri_to_anchor(t.get('@id', ''))}]({t.get('@id', '')})"
                for t in variant_terms
            ]
            relation_rows.append(("Has variant", ", ".join(links)))

    # Shaped by (computed inverse of shapes)
    if shaped_by_index:
        term_id = term.get("@id", "")
        shaping_terms = shaped_by_index.get(term_id, [])
        if shaping_terms:
            links = [
                f"[{uri_to_anchor(t.get('@id', ''))}]({t.get('@id', '')})"
                for t in shaping_terms
            ]
            relation_rows.append(("Shaped by", ", ".join(links)))

    # Activated by (computed inverse of activates)
    if activated_by_index:
        term_id = term.get("@id", "")
        activating_terms = activated_by_index.get(term_id, [])
        if activating_terms:
            links = [
                f"[{uri_to_anchor(t.get('@id', ''))}]({t.get('@id', '')})"
                for t in activating_terms
            ]
            relation_rows.append(("Activated by", ", ".join(links)))

    # Framed by (computed inverse of frames)
    if framed_by_index:
        term_id = term.get("@id", "")
        framing_terms = framed_by_index.get(term_id, [])
        if framing_terms:
            links = [
                f"[{uri_to_anchor(t.get('@id', ''))}]({t.get('@id', '')})"
                for t in framing_terms
            ]
            relation_rows.append(("Framed by", ", ".join(links)))

    # Triggered by (computed inverse of triggers)
    if triggered_by_index:
        term_id = term.get("@id", "")
        triggering_terms = triggered_by_index.get(term_id, [])
        if triggering_terms:
            links = [
                f"[{uri_to_anchor(t.get('@id', ''))}]({t.get('@id', '')})"
                for t in triggering_terms
            ]
            relation_rows.append(("Triggered by", ", ".join(links)))

    # Elicited by (computed inverse of elicits)
    if elicited_by_index:
        term_id = term.get("@id", "")
        eliciting_terms = elicited_by_index.get(term_id, [])
        if eliciting_terms:
            links = [
                f"[{uri_to_anchor(t.get('@id', ''))}]({t.get('@id', '')})"
                for t in eliciting_terms
            ]
            relation_rows.append(("Elicited by", ", ".join(links)))

    # Involved in (computed inverse of involves)
    if involved_in_index:
        term_id = term.get("@id", "")
        involving_terms = involved_in_index.get(term_id, [])
        if involving_terms:
            links = [
                f"[{uri_to_anchor(t.get('@id', ''))}]({t.get('@id', '')})"
                for t in involving_terms
            ]
            relation_rows.append(("Involved in", ", ".join(links)))

    # Characterized by (computed inverse of characterizes)
    if characterized_by_index:
        term_id = term.get("@id", "")
        characterizing_terms = characterized_by_index.get(term_id, [])
        if characterizing_terms:
            links = [
                f"[{uri_to_anchor(t.get('@id', ''))}]({t.get('@id', '')})"
                for t in characterizing_terms
            ]
            relation_rows.append(("Characterized by", ", ".join(links)))

    # Denoted by (computed inverse of denotes)
    if denoted_by_index:
        term_id = term.get("@id", "")
        denoting_terms = denoted_by_index.get(term_id, [])
        if denoting_terms:
            links = [
                f"[{uri_to_anchor(t.get('@id', ''))}]({t.get('@id', '')})"
                for t in denoting_terms
            ]
            relation_rows.append(("Denoted by", ", ".join(links)))

    # Instantiates (computed inverse of isInstantiatedBy)
    if instantiates_index:
        term_id = term.get("@id", "")
        instantiated_terms = instantiates_index.get(term_id, [])
        if instantiated_terms:
            links = [
                f"[{uri_to_anchor(t.get('@id', ''))}]({t.get('@id', '')})"
                for t in instantiated_terms
            ]
            relation_rows.append(("Instantiates", ", ".join(links)))

    # Elaborated by (computed inverse of elaborates)
    if elaborated_by_index:
        term_id = term.get("@id", "")
        elaborating_terms = elaborated_by_index.get(term_id, [])
        if elaborating_terms:
            links = [
                f"[{uri_to_anchor(t.get('@id', ''))}]({t.get('@id', '')})"
                for t in elaborating_terms
            ]
            relation_rows.append(("Elaborated by", ", ".join(links)))

    # Expressed by (computed inverse of expresses)
    if expressed_by_index:
        term_id = term.get("@id", "")
        expressing_terms = expressed_by_index.get(term_id, [])
        if expressing_terms:
            links = [
                f"[{uri_to_anchor(t.get('@id', ''))}]({t.get('@id', '')})"
                for t in expressing_terms
            ]
            relation_rows.append(("Expressed by", ", ".join(links)))

    # Responsible role (computed inverse of isResponsibleFor)
    if responsible_role_index:
        term_id = term.get("@id", "")
        responsible_terms = responsible_role_index.get(term_id, [])
        if responsible_terms:
            links = [
                f"[{uri_to_anchor(t.get('@id', ''))}]({t.get('@id', '')})"
                for t in responsible_terms
            ]
            relation_rows.append(("Responsible role", ", ".join(links)))

    # Accountable role (computed inverse of isAccountableFor)
    if accountable_role_index:
        term_id = term.get("@id", "")
        accountable_terms = accountable_role_index.get(term_id, [])
        if accountable_terms:
            links = [
                f"[{uri_to_anchor(t.get('@id', ''))}]({t.get('@id', '')})"
                for t in accountable_terms
            ]
            relation_rows.append(("Accountable role", ", ".join(links)))

    # Supporting role (computed inverse of isSupporting)
    if supporting_role_index:
        term_id = term.get("@id", "")
        supporting_terms = supporting_role_index.get(term_id, [])
        if supporting_terms:
            links = [
                f"[{uri_to_anchor(t.get('@id', ''))}]({t.get('@id', '')})"
                for t in supporting_terms
            ]
            relation_rows.append(("Supporting role", ", ".join(links)))

    if relation_rows:
        lines.append("| Relation | Terms |")
        lines.append("|---|---|")
        for label, value in relation_rows:
            lines.append(f"| {label} | {value} |")
        lines.append("")

    # Classification diagram (recursive subclass/superclass hierarchy)
    if terms_index and superclass_index:
        lines.extend(render_classification_diagram_md(term, superclass_index, terms_index))

    # Term-level allocations diagram (recursive allocates + allocated by)
    if terms_index:
        lines.extend(render_term_allocates_diagram_md(term, terms_index, allocated_by_index))

    # Breakdown structure diagram
    if terms_index:
        lines.extend(render_breakdown_diagram_md(term, terms_index, represents_index))

    # Allocations diagram (analysis terms only)
    if terms_index:
        lines.extend(render_analysis_allocates_diagram_md(term, terms_index))

    # Architecture diagram (architecture terms only)
    if terms_index:
        lines.extend(render_architecture_diagram_md(term, terms_index))

    # Variability diagram (variant terms only)
    if terms_index:
        lines.extend(render_variability_diagram_md(term, terms_index))

    # Role × Analysis / Breakdown structure / Model responsibility matrix
    if superclass_index:
        lines.extend(render_role_analysis_matrix_md(term, superclass_index))

    # References
    is_referenced_by = term.get("isReferencedBy", [])
    if is_referenced_by:
        ref_links = []
        for uri in is_referenced_by:
            ref = ref_index.get(uri)
            ref_title = ref.get("title", uri_to_anchor(uri)) if ref else uri_to_anchor(uri)
            ref_links.append(f"[{ref_title}]({uri})")
        lines.append(f"**References:** {', '.join(ref_links)}")
        lines.append("")

    # Provenance
    provenance: list[str] = []
    if created := term.get("entryCreated"):
        provenance.append(f"Created: {created}")
    if modified := term.get("entryModified"):
        provenance.append(f"Modified: {modified}")
    creators = agent_names(term.get("entryCreator"))
    if creators:
        provenance.append(f"Creator: {', '.join(creators)}")
    contributors = agent_names(term.get("entryContributor"))
    if contributors:
        provenance.append(f"Contributors: {', '.join(contributors)}")
    if provenance:
        lines.append(f"*{' · '.join(provenance)}*")
        lines.append("")

    return lines


# ---------------------------------------------------------------------------
# Reference rendering
# ---------------------------------------------------------------------------

def render_reference(ref: dict,
                     referenced_terms_index: dict[str, list[dict]] | None = None) -> list[str]:
    lines: list[str] = []

    title = ref.get("title", "*(untitled)*")
    bib_type = bibo_type_label(ref.get("@type"))

    # Heading
    lines.append(f"### {title}")
    lines.append("")

    # Type badge
    if bib_type:
        lines.append(f"*{bib_type}*")
        lines.append("")

    # Status badge (bibo:status CURIE values)
    if status := ref.get("status"):
        if status in BIBO_STATUS_BADGES:
            lines.append(BIBO_STATUS_BADGES[status])
            lines.append("")

    # Abstract
    if abstract := ref.get("abstract"):
        lines.append(f"> {abstract}")
        lines.append("")

    # Bibliographic details table
    bib_rows: list[tuple[str, str]] = []

    authors = agent_names(ref.get("authorList") or ref.get("creator"))
    if authors:
        bib_rows.append(("Authors", ", ".join(authors)))

    editors = agent_names(ref.get("editorList"))
    if editors:
        bib_rows.append(("Editors", ", ".join(editors)))

    if publisher := ref.get("publisher"):
        name = publisher.get("name", publisher) if isinstance(publisher, dict) else publisher
        bib_rows.append(("Publisher", str(name)))

    if issued := ref.get("issued"):
        bib_rows.append(("Issued", issued))
    elif date := ref.get("date"):
        bib_rows.append(("Date", date))

    if edition := ref.get("edition"):
        bib_rows.append(("Edition", edition))

    if number := ref.get("number"):
        bib_rows.append(("Number", number))

    for field, label in [("volume", "Volume"), ("issue", "Issue")]:
        if value := ref.get(field):
            bib_rows.append((label, str(value)))

    pages = ref.get("pageStart")
    if pages:
        page_end = ref.get("pageEnd")
        bib_rows.append(("Pages", f"{pages}–{page_end}" if page_end else str(pages)))

    for field, label in [
        ("doi", "DOI"),
        ("isbn13", "ISBN-13"),
        ("isbn10", "ISBN-10"),
        ("issn", "ISSN"),
        ("eissn", "eISSN"),
    ]:
        if value := ref.get(field):
            bib_rows.append((label, md_inline_code(value)))

    if uri := ref.get("uri") or ref.get("url"):
        bib_rows.append(("URL", f"[{uri}]({uri})"))

    if license_uri := ref.get("license"):
        bib_rows.append(("License", f"[{license_uri}]({license_uri})"))

    if language := ref.get("language"):
        lang = ", ".join(language) if isinstance(language, list) else language
        bib_rows.append(("Language", lang))

    if bib_rows:
        lines.append("| Attribute | Value |")
        lines.append("|---|---|")
        for label, value in bib_rows:
            lines.append(f"| **{label}** | {value} |")
        lines.append("")

    # Referenced terms/properties
    ref_uri = ref.get("@id", "")
    if referenced_terms_index and ref_uri:
        citing = referenced_terms_index.get(ref_uri, [])
        if citing:
            citing_sorted = sorted(citing, key=lambda e: e.get("title", ""))
            has_terms = any(e.get("@id", "").startswith(TERM_BASE_IRI) for e in citing_sorted)
            has_props = any(e.get("@id", "").startswith(PROPERTY_BASE_IRI) for e in citing_sorted)
            if has_terms and has_props:
                section_label = "Referenced Terms and Properties"
            elif has_props:
                section_label = "Referenced Properties"
            else:
                section_label = "Referenced Terms"
            term_links = [f"[{e.get('title', uri_to_anchor(e.get('@id', '')))}]({e.get('@id', '')})"
                          for e in citing_sorted]
            lines.append(f"**{section_label}:** {', '.join(term_links)}")
            lines.append("")

    # Provenance
    provenance: list[str] = []
    if created := ref.get("entryCreated"):
        provenance.append(f"Created: {created}")
    if modified := ref.get("entryModified"):
        provenance.append(f"Modified: {modified}")
    entry_creators = agent_names(ref.get("entryCreator"))
    if entry_creators:
        provenance.append(f"Creator: {', '.join(entry_creators)}")
    entry_contributors = agent_names(ref.get("entryContributor"))
    if entry_contributors:
        provenance.append(f"Contributors: {', '.join(entry_contributors)}")
    if provenance:
        lines.append(f"*{' · '.join(provenance)}*")
        lines.append("")

    return lines


# ---------------------------------------------------------------------------
# Property rendering
# ---------------------------------------------------------------------------

def render_property(prop: dict, ref_index: dict[str, dict]) -> list[str]:
    lines: list[str] = []

    title = prop.get("title", "*(untitled)*")
    status = prop.get("status", "")

    # Heading
    lines.append(f"### {title}")
    lines.append("")

    # Status badge (same plain-string values as terms)
    if status and status in TERM_STATUS_BADGES:
        lines.append(TERM_STATUS_BADGES[status])
        lines.append("")

    # Definition
    if description := prop.get("description"):
        lines.append(f"> {description}")
        lines.append("")

    # Relations table: domain, range, subPropertyOf
    relation_rows: list[tuple[str, str]] = []

    if domain := prop.get("domain"):
        relation_rows.append(("Domain", md_inline_code(domain)))

    if range_val := prop.get("range"):
        relation_rows.append(("Range", md_inline_code(range_val)))

    sub_of = prop.get("subPropertyOf", [])
    if isinstance(sub_of, str):
        sub_of = [sub_of]
    if sub_of:
        links = [f"[{uri_to_anchor(uri)}]({uri})" for uri in sub_of]
        relation_rows.append(("Sub-property of", ", ".join(links)))

    if relation_rows:
        lines.append("| Relation | Value |")
        lines.append("|---|---|")
        for label, value in relation_rows:
            lines.append(f"| {label} | {value} |")
        lines.append("")

    # Source references
    is_ref_by = prop.get("isReferencedBy", [])
    if isinstance(is_ref_by, str):
        is_ref_by = [is_ref_by]
    if is_ref_by:
        ref_links = []
        for uri in is_ref_by:
            ref = ref_index.get(uri)
            ref_title = ref.get("title", uri_to_anchor(uri)) if ref else uri_to_anchor(uri)
            ref_links.append(f"[{ref_title}]({uri})")
        lines.append(f"**References:** {', '.join(ref_links)}")
        lines.append("")

    # Provenance
    provenance: list[str] = []
    if created := prop.get("entryCreated"):
        provenance.append(f"Created: {created}")
    if modified := prop.get("entryModified"):
        provenance.append(f"Modified: {modified}")
    creators = agent_names(prop.get("entryCreator"))
    if creators:
        provenance.append(f"Creator: {', '.join(creators)}")
    contributors = agent_names(prop.get("entryContributor"))
    if contributors:
        provenance.append(f"Contributors: {', '.join(contributors)}")
    if provenance:
        lines.append(f"*{' · '.join(provenance)}*")
        lines.append("")

    return lines


# ---------------------------------------------------------------------------
# Domain rendering
# ---------------------------------------------------------------------------

def render_domain(domain: dict, terms_index: dict[str, dict]) -> list[str]:
    lines: list[str] = []

    title = domain.get("title", "*(untitled)*")
    status = domain.get("status", "")
    deprecated = domain.get("deprecated", False)

    # Heading
    heading = f"### {title}"
    if deprecated:
        heading += " *(deprecated)*"
    lines.append(heading)
    lines.append("")

    # Status badge
    if status and status in TERM_STATUS_BADGES:
        lines.append(TERM_STATUS_BADGES[status])
        lines.append("")

    # Definition
    if description := domain.get("description"):
        lines.append(f"> {description}")
        lines.append("")

    # Scope note
    if notes := domain.get("notes"):
        lines.append(notes)
        lines.append("")

    # Superseded by
    if superseded_by := domain.get("superseded_by"):
        anchor = uri_to_anchor(superseded_by)
        lines.append(f"**Superseded by:** [{anchor}]({superseded_by})")
        lines.append("")

    # Members (3se-onto analysis concepts this domain is accountable for)
    members = domain.get("members", [])
    if isinstance(members, str):
        members = [members]
    if members:
        links = []
        for uri in members:
            term = terms_index.get(uri)
            member_title = term.get("title", uri_to_anchor(uri)) if term else uri_to_anchor(uri)
            links.append(f"[{member_title}]({uri})")
        lines.append(f"**Members:** {', '.join(links)}")
        lines.append("")
    else:
        lines.append(
            "*No members yet — no 3se analysis concept defined for this domain.*"
        )
        lines.append("")

    # Provenance
    provenance: list[str] = []
    if created := domain.get("entryCreated"):
        provenance.append(f"Created: {created}")
    if modified := domain.get("entryModified"):
        provenance.append(f"Modified: {modified}")
    creators = agent_names(domain.get("entryCreator"))
    if creators:
        provenance.append(f"Creator: {', '.join(creators)}")
    contributors = agent_names(domain.get("entryContributor"))
    if contributors:
        provenance.append(f"Contributors: {', '.join(contributors)}")
    if provenance:
        lines.append(f"*{' · '.join(provenance)}*")
        lines.append("")

    return lines


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> int:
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

    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    md: list[str] = ["# 3SE Glossary", "", f"*Generated on {now}*", "",
                     f"This glossary contains **{len(domains)} 3SE domain(s)**, "
                     f"**{len(se3_terms)} 3SE term(s)**, "
                     f"**{len(other_terms)} other term(s)**, "
                     f"**{len(se3_properties)} 3SE property(ies)**, "
                     f"**{len(other_properties)} other property(ies)**, "
                     f"and **{len(references)} reference(s)**.", "", "## Contents", "",
                     "- [Domains](#domains)"]

    # ── Header ──────────────────────────────────────────────────────────────

    # ── Table of contents ───────────────────────────────────────────────────
    for domain in domains:
        title = domain.get("title", "")
        anchor = title_to_anchor(title)
        if domain.get("deprecated"):
            anchor += "-deprecated"
        md.append(f"  - [{title}](#{anchor})")
    md.append("- [3SE Terms](#3se-terms)")
    for term in se3_terms:
        title = term.get("title", "")
        anchor = title_to_anchor(title)
        if term.get("deprecated"):
            anchor += "-deprecated"
        md.append(f"  - [{title}](#{anchor})")
    md.append("- [Other Terms](#other-terms)")
    for term in other_terms:
        title = term.get("title", "")
        anchor = title_to_anchor(title)
        if term.get("deprecated"):
            anchor += "-deprecated"
        md.append(f"  - [{title}](#{anchor})")
    md.append("- [References](#references)")
    for ref in references:
        title = ref.get("title", "")
        anchor = title_to_anchor(title)
        md.append(f"  - [{title}](#{anchor})")
    md.append("- [3SE Properties](#3se-properties)")
    for prop in se3_properties:
        title = prop.get("title", "")
        anchor = title_to_anchor(title)
        md.append(f"  - [{title}](#{anchor})")
    md.append("- [Other Properties](#other-properties)")
    for prop in other_properties:
        title = prop.get("title", "")
        anchor = title_to_anchor(title)
        md.append(f"  - [{title}](#{anchor})")
    md.append("")

    # ── Domains ──────────────────────────────────────────────────────────────
    md.append("---")
    md.append("")
    md.append("## Domains")
    md.append("")
    md.append(f"*{len(domains)} evaluation domain(s) defined by the 3SE framework.*")
    md.append("")

    if domains:
        for domain in domains:
            md.extend(render_domain(domain, terms_index))
            md.append("---")
            md.append("")
    else:
        md.append("*No domains found.*")
        md.append("")

    # ── 3SE Terms ────────────────────────────────────────────────────────────
    md.append("## 3SE Terms")
    md.append("")
    md.append(f"*{len(se3_terms)} term(s) defined by the 3SE framework.*")
    md.append("")

    if se3_terms:
        for term in se3_terms:
            md.extend(render_term(term, ref_index, superclass_index, terms_index,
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
                                  expressed_by_index, validated_by_index=validated_by_index))
            md.append("---")
            md.append("")
    else:
        md.append("*No 3SE terms found.*")
        md.append("")

    # ── Other Terms ──────────────────────────────────────────────────────────
    md.append("## Other Terms")
    md.append("")
    md.append(f"*{len(other_terms)} term(s) sourced from external standards and frameworks.*")
    md.append("")

    if other_terms:
        for term in other_terms:
            md.extend(render_term(term, ref_index, superclass_index, terms_index,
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
                                  expressed_by_index, validated_by_index=validated_by_index))
            md.append("---")
            md.append("")
    else:
        md.append("*No other terms found.*")
        md.append("")

    # ── References ───────────────────────────────────────────────────────────
    md.append("## References")
    md.append("")
    md.append(f"*{len(references)} reference(s).*")
    md.append("")

    if references:
        for ref in references:
            md.extend(render_reference(ref, referenced_terms_index))
            md.append("---")
            md.append("")
    else:
        md.append("*No references found.*")
        md.append("")

    # ── 3SE Properties ───────────────────────────────────────────────────────
    md.append("## 3SE Properties")
    md.append("")
    md.append(f"*{len(se3_properties)} propert(ies) defined by the 3SE framework.*")
    md.append("")

    if se3_properties:
        for prop in se3_properties:
            md.extend(render_property(prop, ref_index))
            md.append("---")
            md.append("")
    else:
        md.append("*No 3SE properties found.*")
        md.append("")

    # ── Other Properties ─────────────────────────────────────────────────────
    md.append("## Other Properties")
    md.append("")
    md.append(f"*{len(other_properties)} propert(ies) sourced from external standards and frameworks.*")
    md.append("")

    if other_properties:
        for prop in other_properties:
            md.extend(render_property(prop, ref_index))
            md.append("---")
            md.append("")
    else:
        md.append("*No other properties found.*")
        md.append("")

    # ── Write output ─────────────────────────────────────────────────────────
    OUTPUT_FILE.write_text("\n".join(md), encoding="utf-8")
    print(
        f"✅ Generated {OUTPUT_FILE} "
        f"({len(domains)} 3SE domain(s), "
        f"{len(se3_terms)} 3SE term(s), "
        f"{len(other_terms)} other term(s), "
        f"{len(references)} reference(s), "
        f"{len(se3_properties)} 3SE propert(ies), "
        f"{len(other_properties)} other propert(ies))."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())

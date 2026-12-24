#!/usr/bin/env python3
# Generates the SHACL files that models built with the ontology are validated
# against (e.g. by 3se-mcp), from the `hasShape` field of the terms.
#
# Output (default directory: _site/shapes):
#   3se-shapes.ttl      every SHACL node shape declared in a term's `hasShape`
#   3se-vocabulary.ttl  the terms as classes (title as rdfs:label) with their
#                       hierarchy (`subClassOf`), and the typed properties
#                       (title as rdfs:label): the vocabulary to build a model
#                       graph ("Physical element - 3SE" -> the term IRI)
#
# A shape targets a class with sh:targetClass and counts the values of a
# relation on the instances of that class. SHACL targets include the
# instances of the subclasses, but only if the validator knows the hierarchy:
# give it 3se-vocabulary.ttl together with the model, e.g. with pySHACL
#
#   pyshacl -s 3se-shapes.ttl -e 3se-vocabulary.ttl model.ttl
#
# In a model, an element is an instance of the IRI of its 3SE term (@id of the
# term) and a relation is the IRI of its property (properties/).
#
# generate_site.py calls build() so that the latest site and every release
# snapshot publish the files at <site>/shapes/, next to the shapes graph page
# (shape_graph_data() feeds it). They can also be generated alone:
#
#   python scripts/generate_shacl.py [--output-dir _site/shapes]

import argparse
import json
import sys
from pathlib import Path

from rdflib import Graph, Literal, Namespace, URIRef
from rdflib.namespace import OWL, RDF, RDFS

TERMS_DIR = Path("terms")
PROPERTIES_DIR = Path("properties")
SH = "http://www.w3.org/ns/shacl#"
CONTEXT = {"sh": SH}


def load_terms(terms_dir: Path) -> list[dict]:
    terms = []
    for file_path in sorted(terms_dir.glob("*.json")):
        try:
            terms.append(json.loads(file_path.read_text(encoding="utf-8")))
        except json.JSONDecodeError:
            continue  # let validate_glossary.py report parse errors
    return terms


def shapes_graph(terms: list[dict]) -> tuple[Graph, int]:
    """Return the graph of all shapes declared in the terms and their count."""
    shapes = [shape for term in terms for shape in term.get("hasShape", [])]
    graph = Graph()
    graph.bind("sh", Namespace(SH))
    graph.parse(
        data=json.dumps({"@context": CONTEXT, "@graph": shapes}),
        format="json-ld",
    )
    return graph, len(shapes)


def classes_graph(terms: list[dict], properties: list[dict]) -> tuple[Graph, int]:
    """Return the vocabulary of the ontology and the number of subclass links.

    Every term is an owl:Class labelled with its title, with its rdfs:subClassOf
    links; every typed property is an owl:ObjectProperty labelled with its title.
    """
    graph = Graph()
    graph.bind("rdfs", RDFS)
    graph.bind("owl", OWL)
    count = 0
    for prop in properties:
        if prop.get("@id") and prop.get("title"):
            graph.add((URIRef(prop["@id"]), RDF.type, OWL.ObjectProperty))
            graph.add((URIRef(prop["@id"]), RDFS.label, Literal(prop["title"])))
    for term in terms:
        iri = term.get("@id")
        if not iri:
            continue
        graph.add((URIRef(iri), RDF.type, OWL.Class))
        if term.get("title"):
            graph.add((URIRef(iri), RDFS.label, Literal(term["title"])))
        parents = term.get("subClassOf") or []
        if isinstance(parents, str):
            parents = [parents]
        for parent in parents:
            graph.add((URIRef(parent), RDF.type, OWL.Class))
            graph.add((URIRef(iri), RDFS.subClassOf, URIRef(parent)))
            count += 1
    return graph, count


def _ids(node) -> list[str]:
    """IRIs of the sh:class values of a node (one class or an sh:or list of them)."""
    if not isinstance(node, dict):
        return []
    if "sh:class" in node:
        return [node["sh:class"]["@id"]]
    alternatives = (node.get("sh:or") or {}).get("@list", [])
    return [a["sh:class"]["@id"] for a in alternatives if "sh:class" in a]


def shape_graph_data(terms: list[dict], site_root: str) -> dict:
    """Return the nodes and edges of the graph of shapes.

    An edge goes from the class that holds a relation to the class it points
    to, labelled with the relation. The shape counts the values of the relation
    on its `focus` class: along the path of the relation when the focus is the
    source, along its inverse when the focus is the target.

    The graph also holds the subClassOf links (``rel`` "subClassOf", from the
    subclass to its parent, no focus nor cardinality), since a subclass is
    bound by the shapes of its parents: those between two 3SE terms, or
    between two classes a shape involves.
    """
    by_iri = {t["@id"]: t for t in terms if t.get("@id")}
    stems = {}
    for term in terms:
        if term.get("@id"):
            stems[term["@id"]] = term["@id"].rsplit("/", 1)[-1]
    edges, nodes = {}, {}

    def node(iri: str) -> None:
        term = by_iri.get(iri)
        nodes.setdefault(iri, {
            "id": iri,
            "label": (term or {}).get("title", iri.rsplit("/", 1)[-1]).replace(" - 3SE", ""),
            "href": f"{site_root}/terms/{stems[iri]}/" if iri in stems else None,
            "external": bool(term) and not (term.get("title", "").endswith("- 3SE")),
        })

    def relation(iri: str) -> str:
        slug = iri.rsplit("/", 1)[-1]
        slug = slug.rsplit("-3se-", 1)[0]
        head, *rest = slug.split("-")
        return head + "".join(w.capitalize() for w in rest)

    for owner in terms:
        for shape in owner.get("hasShape", []):
            focus = shape["sh:targetClass"]["@id"]
            prop = shape.get("sh:property")
            exempt = []
            if prop is None:  # sh:or between a class exemption and the counted path
                for alt in (shape.get("sh:or") or {}).get("@list", []):
                    if "sh:property" in alt:
                        prop = alt["sh:property"]
                    exempt += _ids(alt)
            path = prop["sh:path"]
            inverse = "sh:inversePath" in path
            rel = relation((path["sh:inversePath"] if inverse else path)["@id"])
            value = prop["sh:qualifiedValueShape"]
            values = _ids(value)
            minimum = prop.get("sh:qualifiedMinCount", 0)
            maximum = prop.get("sh:qualifiedMaxCount")
            for v in values:
                source, target = (v, focus) if inverse else (focus, v)
                node(source), node(target)
                key = (source, target, rel, focus, minimum, maximum)
                edges[key] = {
                    "source": source, "target": target, "rel": rel,
                    "focus": focus, "min": minimum, "max": maximum,
                    "message": shape.get("sh:message", ""),
                    "owner": owner.get("title", "").replace(" - 3SE", ""),
                    "exempt": [by_iri[e]["title"].replace(" - 3SE", "") for e in exempt if e in by_iri],
                    "except": [by_iri[e]["title"].replace(" - 3SE", "")
                               for e in _ids({"sh:class": value["sh:not"]["sh:class"]}) if e in by_iri]
                              if isinstance(value.get("sh:not"), dict) else [],
                }
    def is_3se(iri: str) -> bool:
        return by_iri.get(iri, {}).get("title", "").endswith("- 3SE")

    constrained = set(nodes)
    for iri, term in by_iri.items():
        parents = term.get("subClassOf") or []
        for parent in [parents] if isinstance(parents, str) else parents:
            if (is_3se(iri) and is_3se(parent)) or {iri, parent} <= constrained:
                node(iri), node(parent)
                edges[(iri, parent, "subClassOf")] = {
                    "source": iri, "target": parent, "rel": "subClassOf"}
    return {"nodes": sorted(nodes.values(), key=lambda n: n["label"].lower()),
            "edges": sorted(edges.values(), key=lambda e: (e["rel"], e["source"], e["target"]))}


def write_turtle(graph: Graph, path: Path) -> None:
    path.write_text(graph.serialize(format="turtle"), encoding="utf-8")


def build(output_dir: Path, terms_dir: Path = TERMS_DIR,
          properties_dir: Path = PROPERTIES_DIR) -> tuple[int, int]:
    """Write the SHACL files into output_dir; return (shapes, subclass links)."""
    terms = load_terms(terms_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    shapes, n_shapes = shapes_graph(terms)
    classes, n_links = classes_graph(terms, load_terms(properties_dir))
    write_turtle(shapes, output_dir / "3se-shapes.ttl")
    write_turtle(classes, output_dir / "3se-vocabulary.ttl")
    return n_shapes, n_links


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate the SHACL files from the hasShape fields of the terms.")
    parser.add_argument("--output-dir", default="_site/shapes")
    args = parser.parse_args()
    n_shapes, n_links = build(Path(args.output_dir))
    print(f"Done — {n_shapes} shape(s), {n_links} subclass link(s) -> {args.output_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
# Generates the SHACL files that models built with the ontology are validated
# against (e.g. by 3se-mcp), from the `hasShape` field of the terms.
#
# Output (default directory: _site/shacl):
#   3se-shapes.ttl   every SHACL node shape declared in a term's `hasShape`
#   3se-classes.ttl  the class hierarchy of the terms (`subClassOf`)
#
# A shape targets a class with sh:targetClass and counts the values of a
# relation on the instances of that class. SHACL targets include the
# instances of the subclasses, but only if the validator knows the hierarchy:
# give it 3se-classes.ttl together with the model, e.g. with pySHACL
#
#   pyshacl -s 3se-shapes.ttl -e 3se-classes.ttl model.ttl
#
# In a model, an element is an instance of the IRI of its 3SE term (@id of the
# term) and a relation is the IRI of its property (properties/).
#
# generate_site.py calls build() so that the latest site and every release
# snapshot publish the files at <site>/shacl/. They can also be generated
# alone:
#
#   python scripts/generate_shacl.py [--output-dir _site/shacl]

import argparse
import json
import sys
from pathlib import Path

from rdflib import Graph, Namespace, URIRef
from rdflib.namespace import OWL, RDF, RDFS

TERMS_DIR = Path("terms")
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


def classes_graph(terms: list[dict]) -> tuple[Graph, int]:
    """Return the class hierarchy of the terms (rdfs:subClassOf) and its size."""
    graph = Graph()
    graph.bind("rdfs", RDFS)
    graph.bind("owl", OWL)
    count = 0
    for term in terms:
        iri = term.get("@id")
        parents = term.get("subClassOf") or []
        if isinstance(parents, str):
            parents = [parents]
        if not iri or not parents:
            continue
        graph.add((URIRef(iri), RDF.type, OWL.Class))
        for parent in parents:
            graph.add((URIRef(parent), RDF.type, OWL.Class))
            graph.add((URIRef(iri), RDFS.subClassOf, URIRef(parent)))
            count += 1
    return graph, count


def write_turtle(graph: Graph, path: Path) -> None:
    path.write_text(graph.serialize(format="turtle"), encoding="utf-8")


def build(output_dir: Path, terms_dir: Path = TERMS_DIR) -> tuple[int, int]:
    """Write the SHACL files into output_dir; return (shapes, subclass links)."""
    terms = load_terms(terms_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    shapes, n_shapes = shapes_graph(terms)
    classes, n_links = classes_graph(terms)
    write_turtle(shapes, output_dir / "3se-shapes.ttl")
    write_turtle(classes, output_dir / "3se-classes.ttl")
    return n_shapes, n_links


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate the SHACL files from the hasShape fields of the terms.")
    parser.add_argument("--output-dir", default="_site/shacl")
    args = parser.parse_args()
    n_shapes, n_links = build(Path(args.output_dir))
    print(f"Done — {n_shapes} shape(s), {n_links} subclass link(s) -> {args.output_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

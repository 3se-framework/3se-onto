% Concept (term concept-3se, property denotes).
% A concept belongs to an ontology (intensional) and denotes exactly one
% entity (extensional). Each intensional element denotes exactly one
% extensional counterpart, and each extensional counterpart is denoted by
% exactly one intensional element within an ontology. Concepts of different
% ontologies may denote the same entity (equivalence).

:- multifile violation/1, warning/1.

:- dynamic denotes/2, is_composed_of/2.

% denotes is functional: an element denotes at most one counterpart.

violation(denotes_several(S, T1, T2)) :-
    denotes(S, T1),
    denotes(S, T2),
    T1 @< T2.

% denotes is inverse functional within an ontology: two elements may denote the
% same counterpart only if both belong to an ontology and they share none.

violation(denoted_by_several(T, S1, S2)) :-
    denotes(S1, T),
    denotes(S2, T),
    S1 @< S2,
    \+ in_separate_ontologies(S1, S2).

in_ontology(C, O) :-
    is_composed_of(O, C),
    is_a(O, 'ontology-3se').

in_separate_ontologies(S1, S2) :-
    in_ontology(S1, _),
    in_ontology(S2, _),
    \+ ( in_ontology(S1, O), in_ontology(S2, O) ).

% A concept denotes an entity, and one only (see denotes_several/3).

violation(concept_denotes_non_entity(C, T)) :-
    is_a(C, 'concept-3se'),
    denotes(C, T),
    \+ is_a(T, 'entity-3se').

violation(concept_without_entity(C)) :-
    is_a(C, 'concept-3se'),
    \+ denotes(C, _).

% Concept (term concept-3se, property denotes).
% A concept belongs to the 3SE ontology (intensional) and denotes exactly one
% entity (extensional). denotes is bijective (properties/denotes-3se): each
% intensional element denotes exactly one extensional counterpart, and each
% extensional counterpart is denoted by exactly one intensional element.

:- multifile violation/1, warning/1.

:- dynamic denotes/2.

% denotes is functional: an element denotes at most one counterpart.

violation(denotes_several(S, T1, T2)) :-
    denotes(S, T1),
    denotes(S, T2),
    T1 @< T2.

% denotes is inverse functional: a counterpart is denoted by at most one element.

violation(denoted_by_several(T, S1, S2)) :-
    denotes(S1, T),
    denotes(S2, T),
    S1 @< S2.

% A concept denotes an entity, and one only (see denotes_several/3).

violation(concept_denotes_non_entity(C, T)) :-
    is_a(C, 'concept-3se'),
    denotes(C, T),
    \+ is_a(T, 'entity-3se').

violation(concept_without_entity(C)) :-
    is_a(C, 'concept-3se'),
    \+ denotes(C, _).

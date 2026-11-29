% Understanding (term understanding-3se, property elaborates).
% An understanding is a chain of thoughts built by a person to define, explain
% and/or extend concepts and/or their relationships. It elaborates the term
% Concept (properties/elaborates-3se: domain Understanding, range Concept).

:- multifile violation/1, warning/1.

:- dynamic elaborates/2.

% Only an understanding elaborates (domain of elaborates).

violation(elaborates_from_non_understanding(S, T)) :-
    elaborates(S, T),
    \+ is_a(S, 'understanding-3se').

% What is elaborated is the term Concept (range of elaborates), so that every
% concept matches it.

violation(elaborates_non_concept(S, T)) :-
    elaborates(S, T),
    T \== 'concept-3se'.

% An understanding term states what it elaborates. The shape of
% understanding-3se (hasShape) states the same on the models built with it.

warning(understanding_without_elaborates(U)) :-
    is_a(U, 'understanding-3se'),
    \+ elaborates(U, _).

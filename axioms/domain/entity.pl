% Entity (term entity-3se, property isInstantiatedBy).
% An entity is anything that exists or has existed or will exist. It is
% denoted by a concept (domain/concept.pl) and instantiated by things: a thing
% is an individual or a universal which instantiates an entity.

:- multifile violation/1, warning/1.

:- dynamic denotes/2, is_instantiated_by/2.

% An entity is instantiated by things only.

violation(entity_instantiated_by_non_thing(E, T)) :-
    is_a(E, 'entity-3se'),
    is_instantiated_by(E, T),
    \+ is_a(T, 'thing-3se').

% An entity is denoted by a concept (denotes is bijective, see domain/concept.pl).

violation(entity_without_concept(E)) :-
    is_a(E, 'entity-3se'),
    \+ denotes(_, E).

% A thing instantiates an entity.

violation(thing_without_entity(T)) :-
    is_a(T, 'thing-3se'),
    \+ ( is_instantiated_by(E, T), is_a(E, 'entity-3se') ).

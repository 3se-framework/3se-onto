% Thing (term thing-3se).
% A thing is an individual or a universal which instantiates an entity. It is
% the concrete end of the ladder concept - entity - thing (3se-method-explained,
% core concepts): a concept denotes an entity and an entity is instantiated by
% things. A thing is neither a concept nor an entity, denotes nothing and is
% instantiated by nothing. That a thing instantiates an entity is stated in
% domain/entity.pl.

:- multifile violation/1, warning/1.

:- dynamic denotes/2, is_instantiated_by/2.

% A thing is neither a concept nor an entity.

violation(thing_is_not_concrete(T, Other)) :-
    is_a(T, 'thing-3se'),
    member(Other, ['concept-3se', 'entity-3se']),
    is_a(T, Other).

% A thing denotes nothing.

violation(thing_denotes(T, X)) :-
    is_a(T, 'thing-3se'),
    denotes(T, X).

% A thing is not instantiated.

violation(thing_instantiated(T, X)) :-
    is_a(T, 'thing-3se'),
    is_instantiated_by(T, X).

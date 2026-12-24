% Validation (rules on validates and the validation cases that go with it).
% A validation determines whether an entity satisfies requirements; a
% specialised validation is about specialised requirements.

:- multifile violation/1, warning/1.

:- dynamic validates/2, evaluates/2.

% A validation may narrow what its ancestors validate, never widen it. This is
% not the inheritance of core/inheritance.pl: a subclass need not cover every
% target of its parent.

violation(validation_widens_ancestor(V, R, Ancestor)) :-
    validates(V, R),
    sub_class_of_t(V, Ancestor),
    once(validates(Ancestor, _)),
    \+ ( validates(Ancestor, T), is_a(R, T) ).

% A requirement evaluated by a validation case is validated by a validation.
% The requirement itself is expected: validating a superclass is not enough,
% or Validation validates Requirement would cover everything.

warning(evaluated_requirement_not_validated(Case, R)) :-
    evaluates(Case, R),
    is_a(Case, 'validation-case-3se'),
    \+ validates(_, R).

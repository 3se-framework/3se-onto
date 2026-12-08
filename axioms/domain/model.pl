% Model (term model-3se, property expresses).
% A model, whatever its level (meta-metamodel, metamodel, conceptual model,
% concrete model), expresses the term Understanding
% (properties/expresses-3se: domain Model, range Understanding).

:- multifile violation/1, warning/1.

:- dynamic expresses/2.

% Only a model expresses (domain of expresses). Every level of model is a
% subclass of Model, so the axiom covers them all.

violation(expresses_from_non_model(S, T)) :-
    expresses(S, T),
    \+ is_a(S, 'model-3se').

% What is expressed is the term Understanding (range of expresses), so that
% every understanding matches it.

violation(expresses_non_understanding(S, T)) :-
    expresses(S, T),
    T \== 'understanding-3se'.

% The term Model states what it expresses; the other levels of model inherit it.

warning(model_without_expresses) :-
    term('model-3se'),
    \+ expresses('model-3se', _).

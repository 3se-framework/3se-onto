% Relation inheritance along subClassOf.

:- dynamic
    sub_class_of/2,
    produces/2, consumes/2, conveys/2, exposes/2, fires/2.

%  A subclass is expected to declare the typed relations of its parent.
inherited_relation(produces).
inherited_relation(consumes).
inherited_relation(conveys).
inherited_relation(exposes).
inherited_relation(fires).

%! missing_inheritance(?Relation, ?Child, ?Parent, ?Target) is nondet.
%  Parent declares Relation to Target, Child is a direct subclass of Parent
%  and declares neither Target nor a subclass of it (a specialisation of the
%  target satisfies the inheritance).
missing_inheritance(Rel, Child, Parent, Target) :-
    inherited_relation(Rel),
    sub_class_of(Child, Parent),
    Declared =.. [Rel, Parent, Target],
    call(Declared),
    \+ ( Covered =.. [Rel, Child, V],
         call(Covered),
         is_a(V, Target) ).

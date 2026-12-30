# Unapproved designs live apart, and web reading and kit building are separate roles

Any folder of `DATA_DIR/designs` that has `DESIGN.md`, `kit/` and a valid
`render.json` is offered to the director and the researcher at once. Nothing
there knows about approval. So a design job works in `DATA_DIR/design-jobs/<job>/`
and moves the design into `designs/` in one rename once you approve it. A status
beside the folders would have to be asked by everything that lists designs, and a
forgotten check would let a serial use a design that nobody approved.

A design starts from a brief and references on the web. A role that reads web
pages can be tricked by them, so the `design-specifier` has no shell and writes
nothing: it returns text. The `kit-builder` has a shell, as the animator does,
and no web. The `design-comparer` reads the web again, so its folder holds only
the stills and `DESIGN.md`.

Keeping the roles apart is not enough, as the text passes from one to the other.
So you approve `DESIGN.md` before the kit step, and again whenever it changes, as
a researcher's idea reaches no role with a shell before your approval
([0016](0016-ideas-are-saved-with-the-analysis-and-a-failing-one-is-left-out.md)).
The builder gets exactly the approved text, which the database enforces for every
step after the question. The text, the comparison and the brief are refused when
they hold a character that is not shown, such as a control, tag or variation
selector, so emoji that need one are refused too. The comparison reaches the
builder only in a later round, after you were shown it with the design. A fix
round before that gets the reason its kit was rejected, which comes from code and
from the kit's own render.

What remains: your approval is the only check on the text. A page can have the
specifier write something that looks harmless and still misleads the builder, and
a long text is easy to skim. Marking it as data lowers that risk and does not
remove it. The same text later reaches the animator and the other roles of an
episode. The brief reaches the builder too: for a researcher's idea it was written
by a web role, and you saw it in the Inbox when you started the job. The kit is
code that the factory runs as the render command before you approve the design,
with the rights of the account. There is no sandbox. The comparison is the word of
a web role: it is advice, and nothing acts on it. Texts you did not approve stay
in the job's `material/` and in the database, as the record of what you were
asked. The builder is not given them, but its shell could read them.

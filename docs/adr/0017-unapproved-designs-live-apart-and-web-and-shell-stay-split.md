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

What remains untrusted: `DESIGN.md` is written under the influence of web pages,
and the kit builder, with a shell, reads it. Its task marks it as data, which
lowers the risk and does not remove it. Later the animator and others read it
after your approval, which is why it is always part of what you are shown. The
kit is code that the factory runs as the render command, before you approve
anything, with the rights of the account. There is no sandbox. The comparison is
also the word of a web role: it is advice, and nothing acts on it.

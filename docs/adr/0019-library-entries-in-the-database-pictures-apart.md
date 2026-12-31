# Library entries are in the database, folders decide what is ready

The design library stores its entries and the list of their pictures in
Postgres, where the factory's other state is. A proposed design has no design
yet, and publishing refuses a folder that is already there, so it cannot have
one in `designs/`.

Whether a design is ready is not stored as the truth: a usable folder in
`designs/` makes it ready, whatever its entry says, unless it is archived. So a
design that was imported or placed by hand needs no registration, the library
cannot disagree with what production can use, and a publish that was cut off
shows correctly.

The picture files are in `DATA_DIR/design-pictures/<id>/`, not in the design's
folder. A proposed design has no design folder, `import-design` and a design job
own what is in `designs/`, and a role with a shell reads the kit, so web
references must not be in it.

What remains: a stored `ready` entry whose folder is no longer usable is hidden,
and the database and the folders can be read at slightly different moments.

# Laying out a diagram so the first preview is nearly right

Work on paper first: a table of columns and rows, then coordinates. Views laid out by these
rules come out with no overlapping lines and few or no crossings on the first preview.

Or leave out `x` and `y`, and `la-view add` places the boxes: in rows by the bands of the model's
metamodel, top first (for ArchiMate: motivation, strategy, business, application, technology,
implementation and migration), each row ordered to keep lines short
([spec-format.md](spec-format.md), *Boxes la-view places*). That suits the layered question,
"what realizes what", and a first draft of any other: look at the preview, then copy the boxes'
places from the JSON report (`--json`) into the spec and move the boxes the question needs
elsewhere, such as the stages of a flow, left to right. A box placed by hand stays where it is,
and the placed ones go below.

## 1. The reading direction comes from the question

| The view answers | Layout |
|---|---|
| "how does X flow" (data, events, a process) | left → right, one column per stage |
| "what is X made of" | nesting, outer to inner |
| "who uses what" (cooperation) | the hub in the middle, its users around it |
| "what realizes what" (layers) | top → bottom: business, application, technology |

For a flow, order the stages: sources (systems of record, events) → the data they write → the
applications reading it → the data those write → the last consumers.

## 2. Grid

| Thing | Size, spacing |
|---|---|
| A plain box (data object, function) | 120 × 55, la-gram's default |
| An application with nothing inside | 140 × 70 |
| A container | its children plus 40px at the sides, about 40px above the first child for its name, 20px below; given no `w` and `h`, it grows to that |
| Between columns | 80–100px: room for one vertical segment in the middle |
| Between rows | 50–90px |
| A hub many lines enter | a tall box across all rows |

Use multiples of 5 or 10. Nested coordinates are absolute. Start the drawing near (40, 40):
la-gram opens a view at (0, 0), and `add` warns of a drawing that starts beyond 400 in x or y.

## 3. Placement that saves bends

- **Level a data object with its writer.** When the two overlap vertically, the write is a
  straight line. The same for its main reader.
- **Give long skips their own row.** A data object read three columns later goes on the top or
  bottom row, so its line runs above or below everything between.
- **A box with many readers sits in the column before them**, and they enter it from different
  sides, or at different heights on one side, at least 20px apart.

## 4. Routing

`la-view add` routes a line given neither `points` nor `bends`:

1. the boxes overlap vertically → a straight horizontal line through the middle of the overlap;
2. they overlap horizontally → a straight vertical line;
3. otherwise a Z: out of the facing side at the source's middle, across halfway between the
   boxes, into the target at its middle;
4. when that line would run through another box, along another line, or end where another line
   ends on the same box → a route around them, on tracks 10px apart, with as few bends and
   crossings as it finds, at least 10px from the boxes it passes where there is room. The lines
   with `points` or `bends` are routed first, then the straight lines and Zs that are clear, in
   the spec's order, then the rest.

Give `bends` (corners only; the first and last must be level with their box, which the ends are
put on) or `points` (the whole route) for a line routed otherwise, such as one the found route
takes the long way round. A view with many lines between the same rows can leave a line no
track: the report then refuses its Z. What the report says, and what to do:

| Report | Do |
|---|---|
| `overlap on the horizontal line y=…` | two lines share a stretch: give one another `y` with `bends`, or move a box 10–20px |
| `runs through or along box k` | bends that go around k, or move k out of the way |
| `meet … at the same point` | move one end along the border with `bends` or `points` |
| `diagonal segment` | add a bend: every segment is horizontal or vertical |
| `is not level with box` | the end bend's x must lie within the box's width, or its y within its height |
| `boxes overlap` | move one; only a box inside its `parent` may overlap it |
| `the boxes overlap; give points or bends` | a line between two boxes on each other: move one |

Crossings are counted, not refused; overlaps are refused. Aim for none on fewer than about
fifteen lines.

## 5. Look at the preview

Open the PNG before `--write`. Every arrow reads in the flow's direction (a read access points at
the reader); names fit (a 120 × 55 box holds three lines of about 15 characters beside its type's
badge; `add` warns of a name la-gram would cut short, and the preview cuts it as la-gram does);
nothing important is hidden behind a container. A run that stops at a problem draws the spec as it stands, the boxes
and lines at fault in red.

## 6. Leave out

- Relationships nesting shows: a function's Assignment to the component it is drawn in.
- Anything not asked for. A data-flow view does not need the application-to-application Flows
  when another view shows them: say which view does.

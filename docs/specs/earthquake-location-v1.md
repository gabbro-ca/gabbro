# Earthquake location in a 3D model: spec, v1

Updated 2027-01-01 13:57 MST

**Changed 2027-01-01 13:57 MST (issue #713, ruled by the maintainer 2026-12-28 12:43
MST): a table says what its depth or elevation is counted from.** The
key `vertical` said whether a table's third row is depth or elevation
and no more, so two catalogues counted from different references read
as the same quantity. A new key beside it, `vertical_from`, names the
reference (sect. 2, "Where a depth or an elevation is counted from");
`ttfield`, `hypoloc` and `ddreloc` refuse two inputs that name
different ones, naming both, and the last two write `vertical` and
the reference on their output. An input that names none is read as
before, to the same bytes.

**Changed 2026-12-28 21:53 MST (issue #720): `ttfield` refuses a cube spacing
that is not finite, and a station whose near-field box doubles
cannot hold.** A spacing of inf passed the test of a positive one,
and a box whose spacing rounds to 0 at the station's coordinates,
or one of whose nodes lies past the largest double, could read the
cube or the box at an index of nan, a conversion without a value
(C11 6.3.1.4). Each is refused in one line, the axis and its value
named, or the station named and the reason given (sect. 2, sect. 3
item 4). Every other run is the same to the byte.

**Changed 2026-12-15 22:30 MST (issue #505): `hypoloc` takes a `hypo=` of one
column as every event's start.** A flow knows how many events
`stalta` found only once it has run, so it could not make a start
table of the right size with a tool, and wrote one in python; one
column for every event the picks name is now taken, and one line on
stderr says so. A table of any other count that is not the events'
is refused as before. Every output is the same to the byte as from
that many equal columns (L26).

**Changed 2026-12-14 15:29 MST (issue #489): `hypoloc` counts the
events held on the face of a column with no ground, as `ddreloc`
does.** Its summary line now ends "1 held on the face of a column with
no ground" when a solution lies on neither a face of the grid nor the
ground limit and on the face of such a column, the test of the note
below. No location changes. L20 (sect. 6) is the test: beside the
columns with no ground of L16 both tools count one, event 2.

**Changed 2026-12-14 00:11 MST (issue #470, decided on the maintainer's
rules 2026-12-13): `ddreloc` counts the events held on the face of a
column with no ground.** The face of such a column is a face of the
grid since the note below, but the summary line counted only the
events held on a face of the grid and on the ground limit, so an event
that a column with no ground held was written as relocated with
nothing said. The line now counts them too, "3 held on the face of a
column with no ground", as it counts those held on a face of the grid:
an event in the system at the end, on neither a face of the grid nor
the ground limit, whose time reads no node of such a column and a
point the rounding of a float table from it along x or y does (sect.
2, sect. 5 item 4). No location changes: every file that the tools
write in the location group of the reference suite, in the examples of
the two manuals and in `examples/earthquake_location` is the same to
the byte as before this change, and only the summary line of three
runs of L16 differs: the run whose event 0 its picks draw over such a
column counts it and the two others held on that face, three, and the
two runs beside such columns count two and one, their events on the
face itself. L16 (sect. 6) is the test.

**Changed 2026-12-13 23:44 MST (issues #470 and #469, decided on the
maintainer's rules 2026-12-13): a column with no ground is a face of
the grid in both tools.** The nodes of a column of `ground=` with no
ground hold the field's largest time (sect. 3 item 6), which is no
travel time, and both tools read them: within one cell of such a
column the time is a blend of that value and real ones, and within
`h=` more a difference reads it (D12). Since #116 and #229 the tools
only said so. Now such a column is a face, as one of the grid is in
`hypoloc` (#84). A difference along x or y one of whose points would
read a node of such a column is one-sided, from the event's point and
the other point, in both tools (sect. 4 item 1, sect. 5 item 3). A
step is cut along itself where the event's time would first read such
a node, the face of the column, and an event on that face keeps the
part of its step along it (sect. 4 item 3, sect. 5 item 4). In
`ddreloc` the cut is given back to its cluster as at a face of the
grid (#229), and `ddreloc` keeps an event off such a column as
`hypoloc` does, where it took any step (#469). A start, and in
`ddreloc` an event of `hypo=`, whose time reads such a node is put on
the face, the nearest point in x and y of a cell within two cells
whose four corners hold ground, and on the ground limit there if it
is above it; in `ddreloc` the move is given back to its cluster in
the first iteration, as a cut is (sect. 4 item 8, sect. 5 item 4).
`hypoloc`'s rule of #85, a step that would end over such a column
halved and then not taken, is replaced: an event for which no face is
found is kept off the columns themselves, its step cut where it would
first be over one. The flag of #116 and #229 now counts what is left,
an event whose time, or a difference neither of whose points is
clear, still reads such a node (sect. 4 item 5). On the case of #470,
L3's cube with no ground at x of 400 m or less, two events on the
face at x = 450 m and three at 600 and 650 m, exact picks, the starts
of L5: `ddreloc` wrote the five 9.1 to 14.8 m from where they are,
and `hypoloc` the two on the face 18.3 and 15.0 m off, not converged;
both tools now find all five to 0.00 m, converged, as on the same
cube all ground, and count none (L16, L20). On L20 the event that
ends on the face of L13's band was 17.0 m off, not converged, and is
0.001 m off, converged. On L16 the event that its picks draw over a
column with no ground, whose depth was written as inf and the run
refused, is held on the face of the column, 50.5 m from its node over
the column, written relocated with every value finite, and the other
four are 7.2 to 7.8 m off. On L13 the event that cannot cross the
band is held on its face at x = 1300 m, not converged, where it stood
at 1349.9 m. Of the 182 runs of the four tools in the location group
of the reference suite, every file written is the same to the byte as
with the tree before this change but those of the five runs with an
event near such a column: these, L13 across the band, L20, and the
three of L16 named here. L16 and L20 (sect. 6) are the tests.

**Changed 2026-12-13 23:39 MST (issue #468): L7's parity with the
source run again, and the change that explains its figures.** On
L7's inputs the absolute positions of `hypoloc` now differ from the
source's by up to 1.56 m, where L7 recorded $6.1 \times 10^{-5}$ m on
2026-11-16, and those of `ddreloc` by 0.106 m. Building the history
of `hypocore.py`, `hypoloc` and `ddreloc` since then puts all of it on
one ruled change, the one-sided vertical derivative next to the
surface of #81 (#94, D10): L7's start at depth -500 m is put on the
ground limit, so every event runs once within `h=` of the surface.
Given that rule (`parity_location.py --onesided`), the source agrees
with the tools as it did on 2026-11-16. No fault was found, and no
tool changes (sect. 6, L7).

**Changed 2026-12-13 23:03 MST (issue #229): a share given back is held
to `maxstep=` and turns no step against itself.** The rule of the cut
given back (the note of 21:37 below) added the shares after the cap of
`maxstep=`, and nothing held them: in a review of the branch, four
events held on the x face and one inside, the one inside was given
what the face cut from the four, moved 30.0 m in one iteration under
`maxstep=20`, against its own step, and in twelve was driven onto the
face, 134 m from where it is. Now the share of an event whose step it
opposes is shortened until that step stops along its own direction,
and the step and its share are then held to `maxstep=`, shortened
along themselves (sect. 5 item 4, D17). The same case moves 19.5 m in
one iteration and ends 18.3 m off in twelve; at the default
`maxstep=500` it is as before, 24.8 m off. Of the cases of L24, the
four by the x face are 3.4 to 6.2 m from where they are (3.8 to 6.7 m
before this change) and those by the bottom 11.9 to 12.1 m (9.3 to
9.8 m); the event on the face itself is written at the same places,
its origin shifts within $1.5 \times 10^{-12}$ s, and the run with
`below=650` is written as before, to the byte. Every run in which no step is cut is
written as before, to the byte, in the location group of the reference
suite (D17). L24 (sect. 6) is the test.

**Changed 2026-12-13 22:24 MST (issue #229, ruled by the maintainer
2026-12-13): `ddreloc` counts the events it relocates beside a column
with no ground.** Times are read trilinearly across the nodes of a
column of `ground=` with no ground, which hold the field's largest
time (sect. 3 item 6), and differences are taken through them (D12),
so an event within a node spacing plus `h=` of such a column is
placed by values that are no travel times. `hypoloc` says so since
#116, by not marking such an event converged; `ddreloc` said nothing.
The maintainer's ruling, of the three ways put to him (this flag, the
mending of both tools, or the box dropped from #229): the flag now,
and the mending to an issue of its own. The summary line on stderr
now counts the events relocated whose start, held to the grid, or
whose solution is beside such a column, by the test of sect. 4 item 5
that `hypoloc` uses: "2 beside a column with no ground, relocated"
(sect. 2, sect. 5 item 4). Nothing else changes: no location, no
column of the table. The fix of both tools, times not read across
such columns, is #470; that `ddreloc` takes a step over one is #469.
On L3's cube with no ground at x of 400 m or less, two events 50 m and
three 200 and 250 m from the last such column, their picks read from
the fields at the nodes, from the starts of L5: all five are
relocated, 9.1 to 14.8 m from where they are, and the line counts the
two whose start and solution lie within 100 m of that column; on the
same cube all ground the five are found to 0.00 m and the line counts
none. Every file that the two
tools write in the location group of the reference suite, in the
examples of the manual of `ddreloc` and in
`examples/earthquake_location` is the same to the byte as with the
tree before this change; the one summary line of those runs that
gains the count is that of L16 with no ground in one column, three of
whose events are beside it. L16 (sect. 6) is the test.

**Changed 2026-12-13 21:37 MST, issue #229, ruled by the maintainer on
2026-12-06: what the faces and the ground limit cut from a step is
given back to that event's own cluster.** Since #112 a step of
`ddreloc` that would cross a face of the grid of the fields, or the
ground limit, is shortened along itself after the system is solved,
so a step that was cut was no longer the one the tie of sect. 5 item
3 balanced: the centroid of the cluster moved by what was cut, and
when one event could not go where its picks put it, the others were
written about as far back (D17, flags (b) and (c)). The maintainer's
ruling: "give the cut part of the step back to that event's own
cluster". What the two rules cut from the steps of an iteration, the
origin shift with them, is now added in equal shares to the steps of
the events of the same cluster (the clusters of #429) whose step they
did not cut, so that the tie holds on the steps taken; the cut stays
along the step (sect. 5 item 4). A cluster whose every step was cut
gets nothing back. On the cases of L24: with one of five events 100 m
past the x face by its picks, the other four were written 88.0 to
94.2 m from where they are and are 3.8 to 6.7 m; at the bottom, 100.3
to 102.1 m and 9.3 to 9.8 m, the fifth now leaving the system and
written as `hypo=` gives it, on the face, 4 of 5 relocated. With one
of five events on the x face itself, exact picks, the five were
written 3.25 to 3.68 m off and the centroid 3.50 m from that of the
starts, with `niter=12` and with 60; they are found to 0.00 m, and
the centroid with them. With
`below=650` inside L5's cluster, the events 650 and 700 m deep were
written 734.1 and 780.7 m deep and are 650.0 and 697.7 m; the line
counts four held on the limit where it counted one. On valid input
nothing changes: every file that the two tools write in the location
group of the reference suite, in the examples of the manual of
`ddreloc`, by the command lines of the functions test, in
`examples/earthquake_location` and on the tools' side of L7 is the
same to the byte, but in the three runs of L24 named here, the only
ones in which a step is cut and some event of its cluster is not (D17).
L24 (sect. 6) is the test.

**Changed 2026-12-06 07:38 MST, issue #429: `ddreloc` ties the mean of
each cluster.** The four rows of sect. 5 item 3 were one tie for the
catalogue, which let each cluster move where the pairs made several
(the note below). They are now written once for each connected cluster
of the events in the system, the clusters that the note below counts:
found in each iteration from the rows in use in it, each with four
rows that tie the sum of the changes of its events to zero, of the
weight the one tie had, `wcon=` times the median row weight of the
system. A catalogue of several clusters is then written as its
clusters run alone are. On L26's catalogue the three centroids are
written 0.0 m from those of their starts with exact picks, with noise
of 5 ms on P and 10 ms on S, and with twice that noise, where they
were written 21.6, 9.3 and 15.1 m, 62.9, 191.3 and 138.5 m, and 437.8,
620.2 and 192.3 m from them. At 5 and 10 ms the events are 27.8, 25.3
and 19.0 m from where they are in the median, where they were 78.6,
205.5 and 145.0 m, and each cluster run alone gives 27.8, 25.3 and
18.9 m; at each noise every event is written within 1.1 m of where the
run of its cluster alone writes it. The two differ at all because the
median row weight, and the median and the deviation of the
reweighting, are taken over the system. By conjugate gradients
(`densemax=4`) the catalogue is written as by the dense solution, to
the float table. An event in the system with no row in use, each of
its rows of weight being with an event that has left the system, is a
cluster of one. Its own tie holds it: its change is zero, and it is
written where `hypo=` gives it, as relocated, with its rows of weight
in column 6. Under the one tie the change of such an event cost the
rows nothing and it took whatever made the sum of the catalogue zero,
as an event with no derivative did before #112 (D17): with one such
event added to L26's catalogue the sixty were written up to 290 m from
where they are without it, and the event was driven out of the system;
now the sixty are within 0.05 m, and the event stays. A catalogue
whose rows join its events into one cluster in every iteration has the
equations it had, term for term, and is written the same to the byte:
every file that the two tools write in the location group of the
reference suite as it was before #429, in the examples of their
manuals, by the command lines of the functions test and in
`examples/earthquake_location`; each cluster of L26 run alone, at each
noise; and the tools' side of the parity run L7, whose forty events
make one cluster in each of its twenty iterations (sect. 6). The
summary line counts the clusters as in the note below. L26 (sect. 6)
is the test.

**Changed 2026-12-06 06:59 MST, issue #429: `ddreloc` counts the
clusters that no pair joins.** The four rows of sect. 5 item 3 are one
tie for the catalogue: they hold the sum of the changes of every event
in the system at zero. Nothing in item 1 makes the pairs one cluster,
and where they make several, with no pair between two of them, the tie
holds the mean of them all and nothing holds a cluster. Each is then
placed by its own differences, which see a shift of all its events
together only weakly, and the noise of the picks goes into that shift.
On a cube of 31 nodes of 100 m with sixteen stations and three
clusters of twenty events 1100 m or more apart (L26): with noise of
5 ms on P and 10 ms on S the three centroids are written 62.9, 191.3
and 138.5 m from those of their starts, and with exact picks 21.6, 9.3
and 15.1 m, at exit 0 with all sixty relocated, where each cluster run
alone keeps its centroid to 0.0 m. It needs no small `maxsep=`: the
ten nearest of each event (`maxngh=10`) are of its own cluster of
twenty, so two swarms of more than `maxngh=` events each are two
clusters at any `maxsep=`. A larger `wcon=` mends nothing, the mean of
the catalogue being held already, to 0.00 m. The arithmetic is not
changed here. The connected clusters of the events in the system are
found in each iteration from the rows in use in it, those with weight
between two events in the system, and not from the pairs as found: the
rows in use are what the system of that iteration holds. An event in
the system with no row in use is a cluster of one. The summary line on
stderr counts the clusters of the last iteration when there is more
than one, "3 clusters that no pair joins", and says nothing of one
(sect. 2, sect. 5 item 3, D6, D17). Such a catalogue is to be run one
cluster at a time; `pairsout=` gives the rows to find the clusters
from. No location changes: every file that the two tools write in the
location group of the reference suite as it was, in the examples of
their manuals, by the command lines of the functions test and in
`examples/earthquake_location` is the same to the byte, and no summary
line of those runs gains a count, each being of one cluster. L26
(sect. 6) is the test.

**Changed 2026-12-06 00:55 MST, issue #371, ruled by the maintainer on
2026-12-05: a station table says whether it holds depth or elevation.**
`ttfield stations=` and `datavec recs=` are both n1 = 3 by stations,
depth down in one and elevation up in the other, and a table given to
the wrong one ran with every height negated. The header key `vertical`
says which a table holds (sect. 2): `ttfield` refuses a table of
elevations, and reads one that says nothing as depth, as before, with
one line on stderr. `test_ttfield` holds it.

**Changed 2026-12-05 22:54 MST, issue #229: an event that `ddreloc` leaves
out is in no pair.** The pairs were found from the positions of
`hypo=` (sect. 5 item 1) before the events off the grid were known, so
an event left out was paired as any other, its rows without weight. It
took a neighbour's place among the `maxngh=` of the events near it,
and its pairs and rows were counted in the summary line and in
`ddreloc_pairs=`, and written by `pairsout=`. The events that take no
part, those that `hypo=` gives off the grid or over a column with no
ground (sect. 5 item 4), are now found first, and item 1 makes no pair
with one: it is no neighbour and takes none. `pairhypo=` changes
nothing in this: it gives the positions the distances are taken from,
and `hypo=` says which events take part. Rows given with `pairs=` are
kept as given, those of such an event without weight (sect. 5 item 6).
On L5's inputs with event 3 of `hypo=` off the grid the counts were 10
pairs and 160 differential times and are 6 and 96, those of the other
four. With `maxngh=1`, the pairs found from the planted positions and
event 0 of `hypo=` below the last node, event 2, whose nearest
neighbour is event 0, was left with no row of weight and was not
relocated, 3 of 5 from 4 pairs; it now pairs with the next one, 4 of 5
from 3 pairs. On the cube of 31 nodes of 100 m (D17), twenty events
within 150 m of the bottom with three of `hypo=` given 10 to 60 m
below the last node: 129 pairs were counted and 103 are, the seventeen
others move by 5.4 m at most, and their error about the centroid goes
from 16.3 m in the median and 29.9 m at most to 15.3 and 29.5 m; by
the x face, 120 pairs and 102, 2.6 m at most, 14.2 and 25.0 m to 14.1
and 25.0 m. On valid input nothing changes: with no event left out the
pairs are those found before, and every file that the two tools write
in the location group of the reference suite, in the examples of their
manuals, by the command lines of the functions test and in
`examples/earthquake_location` is the same to the byte. The three runs
of L24 with an event of `hypo=` off the grid write the same values
under a header that counts 6 pairs where it counted 10 (D17). L24 and
L16 (sect. 6) are the test.

**Changed 2026-12-05 22:47 MST, issue #229: `ddreloc` leaves out an event
that `hypo=` gives over a column with no ground.** The ground limit of
such a column is minus infinity. An event given over one was put on
it, and the run ended at the last guard of #113, after a line of
numpy's warning, with the words "event 0 has a location that is not
finite": one event stopped the catalogue. Where a step took such an
event out of its column it went on from the last node of the fields:
with no ground under any of the five events of L5 and two of them
given below the last node, the run exited 0 with 3 of 5 relocated,
written 1201 to 1254 m from where they are. `hypoloc` refuses a start
over such a column (sect. 4 item 8), and the notes of #113 and #116
left a check like it with #112, which did not make it. The check is
now that of #112 for an event off the grid, by the same steer ("a flag
is fine, don't narrow or over-reject"): the event is out of the system
from the start, its rows carry no weight, it is written as given with
columns 5 and 6 at 0, and the summary line counts it, apart from the
events off the grid (sect. 2, sect. 5 item 4, D17). When no pair is
left without an event of either kind the run is refused in one line
that counts them and names the kinds. On L5's inputs with no ground in
the column under event 0 of `hypo=`, the run is taken and says one
line, "4 of 5 events relocated", and the other four are found to
0.00 m where their start errors have zero mean. Two things stay as
they were: a step that takes an event over such a column is still
taken, and that event still ends at the last guard (`ddreloc` has not
the rule of #85); and times are still interpolated across such columns
(D12). On valid input nothing changes: every file that the two tools
write in the location group of the reference suite, in the examples of
their manuals, by the command lines of the functions test and in
`examples/earthquake_location` is the same to the byte, and the one
run of those that differs is L16's, which was refused and is taken.
L16 (sect. 6) is the test.

**Changed 2026-12-05 22:42 MST, issue #229: `ddreloc` says which events it
holds.** Since #112 a step is cut at a face of the grid of the fields
and at the ground limit (sect. 5 item 4), so an event whose picks put
it past a face is written on the face, with column 5, relocated, at 1,
and nothing in the output said that it was held there: `hypoloc` says
as much by not marking such an event converged, and by its column 10
at the ground limit. The summary line on stderr now counts the events
held, from the solution written, as column 10 of `hypoloc` is (D12):
those relocated onto a face of the grid (the first or the last node of
x or y, or the last depth node), and those relocated onto the ground
limit of their column, apart, each count given when it is not zero
(sect. 2, sect. 5 item 4, D17). The output table is not changed: it
has no column for the mark, and a reader finds the same events from
the rows, as sect. 2 says. With one of five events 100 m past the x
face or below the bottom by its picks, the line ends "1 held on a face
of the grid of the fields"; with `below=1700` under the ground of L23,
"5 held on a face of the grid of the fields"; with `below=650` over
the cluster of L5, "1 held on the ground limit", the other four
written 81 to 93 m deeper than they are, which is flag (b) of D17 at
the ground limit. On valid input nothing changes: every file that the
two tools write in the location group of the reference suite, in the
examples of their manuals, by the command lines of the functions test
and in `examples/earthquake_location` is the same to the byte, and in
none of those runs is an event held but in the three of L24 named
here, whose line gains its count. L24 (sect. 6) is the test.

**Changed 2026-12-04 17:52 MST, issue #195: double picks or fields
give double output.** `hypoloc` read double picks and fields and computed in
float64, but narrowed its locations and `residout=` to float32 at the
write. The picks, `ttp=` and `tts=` are its data: when one of them is
double, both outputs are now written as `native_double`, computed in
double throughout as before; otherwise they are float, the same to the
byte. `ground=` and `hypo=` are tables and do not decide: the cube is
read for which nodes are air, and the starts are where the search
begins, not values that reach the output; `ground=` is read as
float32 for that test, as before (sect. 3 item 1). A warning numpy
prints for float input names the lines it did (2026-12-04 18:00 MST). L25
(sect. 6) is the test. `ddreloc` does the same
(2026-12-04 17:53 MST): its data are the picks, `ttp=`, `tts=` and `hypo=`,
whose values an event left out is written with; `ground=`,
`pairhypo=` and `pairs=` are tables. `pairsout=` follows the output:
in a double run it is double, which holds every pick index exactly,
so its refusal at $2^{24}$ picks is a float run's only (sect. 5
item 6). L25 holds `ddreloc` too.

**Changed 2026-12-03 15:07 MST, issue #112: `ddreloc` holds an event
to the grid of the fields.** It had no rule at the faces of the
travel-time grid; #84 left it so on purpose. Past a face the
interpolant reads the face (sect. 3 item 2). From `h=` past it both
points of a central difference along that axis read one value, and an
event there has no derivative on that axis: the four rows that tie the
mean change to zero (sect. 5 item 3) then move it at no cost, by
whatever the rest of the cluster asks. In the flow of
`examples/earthquake_location` as it was at 83ce1a8, whose cube ended
1200 m deep, event 26 went from 1177.7 m to 2051.3 m deep, 851 m below
the last node, and was written relocated, the summary line counting 30
of 30. Two rules now hold (sect. 5 item 4, D17). A step that would
cross a face is shortened along itself to the face, and an event on a
face keeps the part of its step along it, as in `hypoloc` (sect. 4
item 3); and the ground limit is that of #122, never under the last
node, so that `below=` moves no event off the grid in `ddreloc`
either. An event that `hypo=` itself gives off the grid, its x or y
past a face or its depth below the last node, takes no part: its rows
carry no weight, it is written as given, and columns 5 and 6 are 0.
`hypoloc` refuses a start there (sect. 4 item 8); here the event is
flagged and left out, by the maintainer's steer for these fixes ("a
flag is fine, don't narrow or over-reject"), so that one event does
not stop a catalogue. When such events leave no pair without one, the
run is refused in one line that counts them. On that flow, from the
absolute locations of 83ce1a8, two of which lie below the cube: 28 of
30 are relocated, the two are written as given, and event 26 is held
on the last node, 1200 m deep. With one event of `hypo=` 90 m below
the last node, the five events of L5 were all written relocated, 541
to 576 m from where they are; now that event is left out and the other
four are found to 0.00 m. On valid input nothing changes: every file
that the two tools write in the reference suite, in the examples of
their manuals and in `examples/earthquake_location` is the same to the
byte, and so is every run tried in which the build of main moved no
event off the grid (D17). What is not mended is flagged in D17: an
event held on a face is written relocated with nothing that says it
was held, and its neighbours are placed by it. Two matters that
earlier notes left with #112 are not part of this change and stay as
they were: an event of `hypo=` over a column with no ground still
meets the last guard of #113, and times are still interpolated across
such columns (#116, D12). L24 (sect. 6) is the test.

**Changed 2026-12-03 14:45 MST, issue #122: the ground limit is never
under the last node of the fields.** `below=` keeps an event that many
metres under the ground surface (sect. 4 item 3). A finite `below=`
larger than the depth of the fields put that limit under their last
node, and `hypoloc` wrote every event on it: with `below=5000` on
fields that end 2900 m deep, the five events of the issue's case, 740
to 900 m deep, were written 5000 m deep, 2100 m under the last node,
three of them marked converged. The rule of #84 held an event to the
grid before the limit was applied, not after. Now the limit of a
column is the ground surface less `below=`, or the last node of the
fields where that would be deeper (sect. 4 items 3 and 7), so the
limit moves no event off the grid. **Ruled 2026-12-03 15:31 MST, the
maintainer: a `below=` deeper than the fields under every column is
refused** in one line that gives the depth they reach under the
ground, in both tools: no event could be placed, and the issue's
`below=5000` is such a value (D16). Under some columns only it is
taken, since the limit is a column's own: under ground with relief
one `below=` can be too deep for the columns of a valley and right
for the rest, and there the events are written on the last node, none
marked converged, each with column 10 = 1. On valid input nothing changes: a limit
on the grid is the number it was, and every file that the two tools
write in the reference suite, in the examples of their manuals and in
`examples/earthquake_location` is the same to the byte (D16).
`ddreloc` reads the limit in a routine of its own, which is changed
with #112. L23 (sect. 6) is the test.

**Changed 2026-12-03 13:14 MST: the rows of the double difference given.**
`ddreloc` takes `pairs=`, the rows as a table of pick indices, in
place of finding them (sect. 5 item 6), and `pairsout=`, where it
writes the rows it used. The matched-filter detections of the Kilauea
relocation are tied to their template events and to each other by
cross-correlation times, rows that no distance rule finds; their
caller builds those rows and adds them to the catalogue's, which
`pairsout=` writes. Without the options nothing changes. Written on
2026-11-30 as draft #110, where the test was L13.

**Changed 2026-12-03 13:03 MST: the bootstrap of the arrivals.** Sect. 7 left
it out of scope; the Kilauea relocation of record quotes its errors
(Aaron 2026-11-30: the relocation is adopted through gabbro, its
dependents with it). `hypoloc` and `ddreloc` take `boot=`, a seed:
each event's picks are drawn with replacement under it (sect. 4 item
9) and every pick is weighed by its count, a row of the double
difference by the root of its two counts (sect. 5 item 5).
`ddreloc` takes `pairhypo=`, the positions the pairs are found from,
so that the replicates keep the pairs of the full-data run. Without
the two options both tools are as before, bit for bit. D15 records
where the source's bootstrap differs and why this one does not
follow it, as the maintainer ruled on 2026-12-03. Written on
2026-11-30 as draft #109, where these were item 7, D12 and L12.

**Changed 2026-12-01 00:06 MST, issue #116: an event that starts or
ends beside a column with no ground is not marked converged.** Every
node of a column of `ground=` with no ground holds its field's largest
time (sect. 3 item 6), which is no travel time. Within one cell of
such a column the interpolated time is a blend of that value and real
ones, and within `h=` more a difference reads it: events with exact
picks that started on the first column with ground were written
converged 171 to 405 m from where they are in the issue's cases. The
maintainer's ruling: the first step only. An event whose start, or
whose solution, is where its time or one of its differences reads a
node of such a column is not marked converged: column 9 is 0, and the
summary line counts it and says how many there are (sect. 2, sect. 4
item 5). It is a flag, not a mend: every event is located exactly as
before, and with one start no value of a row changes but column 9.
With several starts a flagged start is treated as a start that did not
converge, so the choice among an event's starts can change, and its
row with it. On the trial of D12 with exact picks, the 17 events that
were marked converged more than 100 m off are all flagged, and the 20
that were 1 to 100 m off, and 8 of the 98 that were found within 1 m;
none of the 150 control events is (D12 has the count with noise and
with several starts). The mending of the reading itself, times not
interpolated across such columns, is deferred with #112. L20 (sect. 6)
is the test.

**Changed 2026-12-01 00:01 MST, issue #117: an event whose picks come
from fewer than three stations is refused.** Four picks are not always
enough for four unknowns: P and S at one station give one distance, so
P and S at two stations leave a circle of positions that fit them with
no residual, and `hypoloc` returned one point of it, marked converged,
170 m and 89 m from the event in the issue's two cases. The
maintainer's ruling: refuse it, as an event with fewer than four picks
is. An event of `hypo=` whose picks come from fewer than three
stations is now refused in one line that names the event and the count
of its stations, after the count of its picks (sect. 2, sect. 4 item
2, D8). P at four stations and P and S at three are taken as before,
and every event with picks at three stations or more is located as
before, to the bit. D8 says what a count of stations still lets
through: three stations in a line leave a circle too. The test of the
rank of an event's equations that the issue also offered was ruled not
wanted now. L19 (sect. 6) is the test.

**Changed 2026-11-30 23:42 MST, issue #119: an `h=` or a `below=` that
is not a length is refused.** `h=` is the step of the differences that
give the gradient (sect. 4 item 1). `h=0` was refused; `h=inf`, or a
value like `1e30`, was taken, every difference came out zero, no event
moved, and each was written at its start as converged, 131 and 206 m
from the two events of the issue's case. `ddreloc` reads `h=` in the
same routine and did the same. `below=inf` put every event at an
infinite depth: `hypoloc` caught that only at its last guard, after a
line of numpy's warning, and `ddreloc` wrote it. Now an `h=` or a
`below=` that is not finite is refused in one line where it is read,
in both tools. A finite `h=` is held to the grid: one of more than
half the extent of the fields on an axis is refused, with the axis
named. Past half, there are positions about the middle of that axis
with no point `h=` away on the grid on either side, so the difference
of sect. 4 item 1 cannot be taken there; what the tools then computed
was a difference to a face divided by `h=`. `h=5000` on a cube 3000 m
a side, which the issue showed finding two events to half a metre, is
such a case and is now refused: of 200 events with exact picks it left
24 not converged, the largest error 55 m, and `ddreloc` wrote the five
events of a cluster 146 to 345 m off, all relocated (D14). On valid
input nothing changes: every run of the two tools in the reference
suite, L7's inputs and the example give the same values to the bit as
before. L18 (sect. 6) is the test.

**Changed 2026-11-30 23:40 MST, issue #118: a field that holds a nan
or an inf is refused in one line.** `ttfield` writes neither (D4), so
a `ttp=` or `tts=` that holds one is damaged or is not `ttfield`'s.
`hypoloc` exited 1 and wrote nothing, which was right, but said so
with a python traceback of 23 lines, from the choice among the starts
of an event whose misfit was nan at every start. `ddreloc` gave no
traceback and no word: a row that read a nan lost its weight and the
run went on. With a nan in one field of twelve about a cluster of five
events it exited 0 and wrote all five as relocated, with 88 rows of
weight an event for 96, 1.3 to 6.6 m from where the clean fields put
them; with every pick reading a damaged field it refused, naming
another cause (that no differential time was left at iteration 1).
Both tools now test the times and the derivatives they read, each time
they read them, and refuse the first that is not finite in one line
that names the file, the event, the station and the place (sect. 2,
sect. 4 item 1, sect. 5 item 3). The check is made there, not on the
whole fields as they are opened, by the cost measured in D14.
`vpvs=inf` made every S time infinite, with the same traceback, and is
refused where it is read. On valid input nothing changes: every run of
the two tools in the reference suite, L7's inputs and the example give
the same values to the bit as before. L17 (sect. 6) is the test.

**Changed 2026-11-30 23:37 MST, issue #113: `ddreloc` refuses an
`air=` that leaves no ground, and writes no location that is not
finite.** With `air=nan`, or an `air=` above every velocity, no node
of `ground=` counts as ground, every column has a surface of minus
infinity, and `ddreloc` put every event on that limit and wrote it
with depth = inf, relocated 1, exit 0, as `hypoloc` did before #85.
The two refusals of `hypoloc` are now made where the model is opened,
which both tools share, so `ddreloc` gives them in the same words:
"air= must be finite" and "every node of ground= is air: no velocity
above air=" (sect. 2). `ddreloc` also has `hypoloc`'s last guard: a
row that is not finite is refused, its event named, and nothing is
written. That guard now meets an event of `hypo=` over a column with
no ground, which `ddreloc` wrote at an infinite depth too; there the
refusal follows a line of numpy's warning, and a check of `hypo=` like
`hypoloc`'s is left with the matter of where `ddreloc` moves events
(#112). On valid input nothing changes: every run of the two tools in
the reference suite, L7's inputs and the example give the same values
to the bit as before. L16 (sect. 6) is the test.

**Changed 2026-11-30 12:47 MST, issue #95: the accuracy near the
ground surface with the defaults is stated as a limit.** With the
defaults (`h=50`, `steptol=5`) an event whose solution lies near the
ground surface, or on a plane of nodes of a coarse grid, is found to
one or two metres, where exact picks elsewhere are found to
centimetres: an event 100 m deep on a 100 m grid is found 1.19 m off
from a start 200 m deep, and L3 said 0.5 m without saying where. The
maintainer's ruling: "yes a stated limit". Nothing in the method
changes and no default moves (D7). L3 now says where its 0.5 m holds
(sect. 6), the manual states the limit in numbers and what to give,
and D13 records the ruling, the numbers and what to set: a smaller
`h=`, a smaller `steptol=`, or both. D10's flagged items (a) and (b)
are this matter and point there.

**Changed 2026-11-30 12:45 MST, issue #85: columns with no ground.** A
column of `ground=` with no ground has a surface of minus infinity; an
event over one was put on the ground limit, that is at that elevation,
and written with depth = inf, converged 1, exit 0. `air=nan`, or an
`air=` above every velocity, did it to every event. Now `air=` must be
finite, a cube with no ground is refused in the words of `ttfield`
(every node is air), and a start over a column with no ground is
refused in one line that names the event (sect. 2, sect. 4 item 8). An
iterate cannot move over such a column either: a step that would end
over one is halved, five times at most, and then not taken (sect. 4
item 3). The event is written where it stands, over ground; its full
step stays long, so it is not marked converged. And `hypoloc` refuses
to write a location that is not finite, whatever made it so. An event
that never comes over such a column is located as before, bit for bit
(D12). What this does not mend is flagged in D12: next to a column
with no ground the times themselves are wrong, because its nodes hold
the field's largest time (sect. 3 item 6). `ddreloc` is not changed
and has the fault (D12). L13 (sect. 6) is the test.

**Changed 2026-11-30 12:45 MST, issue #84: the faces of the
travel-time grid.** The interpolant clips an index to the grid (sect.
3 item 2), so past a face both points of a central difference read one
value, the derivative along that axis is exactly zero, and an event
there never moved on that axis and was marked converged: 150 m from an
event with exact picks in the issue's case, from a start 90 m past the
x face or below the bottom. Iterates that began inside ended there
too: of 300 events within 150 m of a face, with noise of 10 ms on P
and 20 ms on S, 28 ended off the grid and 25 of them were marked
converged. Three rules now hold an event to the grid. A start whose x
or y is off the grid of `ttp=`, or whose depth is below its last node,
is refused in one line that names the event and the axis, and so is
such a depth of `zstarts=`; a start above the grid is above the ground
and is put on the ground limit as before (sect. 4 item 8). A step that
would cross a face is shortened along itself to the face, and an event
on a face keeps the part of its step along it (sect. 4 item 3). And
where a point of a difference would be off the grid, the difference is
one-sided, from the event's own point and the point `h=` from it on
the grid, as #81 made the vertical one at the ground surface (sect. 4
item 1). An event whose picks put it past a face is held on the face
with a full step that stays long, so it is not marked converged, and
the summary line counts it so. The maintainer's direction was to keep
the central differences and to mark no event converged where a point
of its differences is off the grid. That rule was built and measured
first, and the one-sided difference was taken on the numbers of D12:
on the 300 events, against the locations of the same picks in a cube
six nodes larger, the direction's rule left 2 events converged more
than 25 m from where the larger cube puts them, 102 m at most, and
marked not converged 67 of the 71 whose solution lies within `h=` of a
face; the one-sided difference leaves none past 19.3 m, as far as
events far from any face differ between the two cubes, and converges
all 71 within 4.0 m. An event that never comes within `h=` of a face
is located as before, bit for bit (D12). Two things the change showed.
`examples/earthquake_location` ended its cube at 1200 m, with one of
its start depths on that face; two of its thirty events were written
below it, and a start of a third ended there. Its cube now reaches
1600 m (D6, D12). And L7's command named a start depth of 2000 m in a
cube that ends at 1350 m; it now runs the other five (sect. 6).
`ddreloc` is not changed and has the fault (D12). L12 (sect. 6) is the
test.

**Changed 2026-11-30 12:44 MST, issue #91: column 10 is 1 only for a
solution on the ground limit.** The flag was set whenever an event
touched the limit, its start included, and was never cleared: of two
runs that reached the same point 800 m deep, the one that began at
depth 0 carried 1 and the one that began in the ground carried 0. Now
it is set when the run ends, from the solution written: 1 where its
depth is the ground limit of its column, 0 otherwise (sect. 2, sect. 4
item 7). No position, time or count changes. On the inputs of L9 and
of L7, checked by checksum against the build of main, the column alone
differs, 1 to 0: in the three rows of L9's start at the surface, and
in 14 of L7's 40 rows, events 290 to 942 m deep that kept a start
above the limit. L15 (sect. 6) is the test.

**Changed 2026-11-30 12:44 MST, issue #87: an event with fewer than
four picks is refused.** An event has four unknowns, its position and
its origin shift (sect. 4 item 2). With two or three picks `hypoloc`
returned a location all the same: the damping of sect. 4 item 3 keeps
the singular normal equations solvable, the step came out short, and
the event was marked converged with a residual of zero, 174 m and 45 m
from the event in the issue's case. Now an event of `hypo=` with fewer
than four picks is refused in one line that names the event and its
count, as an event without a pick was (sect. 2, D8). Every pick
carries weight when a run begins, so the count of picks is the count
that matters there. Nothing else changes: an event with four picks or
more is located as before. D8 flags what a count cannot catch. L14
(sect. 6) is the test.

**Changed 2026-11-29 22:43 MST, issue #81: the vertical derivative
next to the ground surface.** With the defaults (`h=50`, `below=25`)
an event that started at the ground surface, or was pushed to the
ground limit in the first iterations, never left the limit. On the
limit the upper point of the central vertical difference is 25 m up
in the air, where sect. 3 item 6 makes the time grow upward at the
ground's slowness: at the start of the issue's first case, on a 100 m
grid, the derivative with elevation came out +4.7 to +7.7 ms per
100 m at the twelve stations where the exact one is -0.5 to -2.4, the
step pointed up, and it was cut at the limit; the one-sided
difference gives -4.8 to -0.9. The maintainer's ruling: use the
published. The constants stay the defaults (D7) and the derivative
changes: where the upper point of the vertical difference would be
above the ground surface, `hypoloc` now takes the derivative from the
event's point and the point `h=` below it (sect. 4 item 1). `ddreloc`
keeps the central difference everywhere (sect. 5 item 3). An event
that never comes within `h=` of the surface is located as before, bit
for bit. D10 records how that was checked, how the form was chosen
and what it does not mend.

**Changed 2026-11-29 22:43 MST, issue #83: on cells that are not cubic
the start looks past the neighbour along a finer axis.** The start
froze a node next to the level at the distance built from the
crossings between it and its six neighbours alone. With unequal
spacings the crossing along a finer axis lies more than one of its
spacings away and went unseen, the distance came from the coarser
axes alone, too long by up to the largest spacing, and a frozen node
is never updated. On the constant model of L1, cutting the depth
spacing from 50 m to 10 m raised the largest error over L1's region
from 4.54 ms to 8.34 ms and the mean from +1.10 to +3.53 ms. Now a
finer axis is walked to the first change of sign and the crossing
placed linearly in the cell that brackets it (sect. 3 item 5). Those
cells give 1.57 ms, mean +0.49; cells of (50, 10, 50) m give 4.44 ms
where they gave 8.34; L1's gradient gives 2.48 and 2.74 ms on the two
where it gave 10.31 and 10.66; and (20, 100, 100) m give 9.39 ms where
they gave 19.58, against 11.08 ms on cubic cells of 100 m. An axis of
the largest spacing still looks one node, so on cubic cells nothing
is walked and the field is the same to the bit: checked on the inputs
of L1 to L6 and L10, of the tool's example and smoke check, and of
`examples/earthquake_location`. Walking each axis no further than the
largest spacing, the reach the coarsest axis has, was tried first and
not taken: it gave 2.44 ms on the (10, 50, 50) m cells but 12.67 ms
on (20, 100, 100) m, past the cubic 11.08, since it is the cubic
rule sampled more densely. What is still missed is a crossing past
the neighbour on the coarsest axis, as on cubic cells: (100, 20, 100)
m give 11.48 ms against that 11.08, and on two levels with the
default box (20, 100, 100) m give 6.07 ms against 4.23. L11 (sect. 6)
is the test.

**Changed 2026-11-29 22:34 MST, issue #80: ground above the
near-field box no longer starts a false level.** With two levels,
$t_c$ came from the box's sides and bottom alone and every coarse node
outside the box held $\phi = 1$. Where the isochron reached ground
above the box's top, a node inside the level had a node above it
without a time, the change of sign between the two was taken for the
level, and all the ground above started from $t_c$: a station 150 m
deep in 3000 m/s read 0.1649 s at the node 150 m above it, where
$R/v$ is 0.0500 s, and a surface station 150 m from a wall 300 m high
was up to 64.3 ms late on the plateau. Now the first coarse layer
above the box's top holds the box's time continued up to it, and
$t_c$ comes no later than the earliest of those times (sect. 3 item
4). The buried station reads 0.0496 s at that node and every node of
its cube is within 4.0 ms; the plateau is within 8.6 ms with the
default box, and within 5.8 ms with `boxup=40` as before. The level
is then smaller than the box allows at its sides, so the box holds
less of the near field; a box that reaches the air above the ground
the level meets (`boxup=`) keeps all of it. Where no ground node of
that layer lies over ground inside the box, which is every case with
nothing but air above the box, the rule is the old one and the field
is the same to the bit: checked on the inputs of L1 to L6, of the
tool's example and smoke check, and of `examples/earthquake_location`.
It is also the same where such nodes exist but the old level reached
neither them nor a node under them (five of the sixteen stations of
`examples/earthquake_location` with `fine=10`). The plainer change,
to count the box's top face with its sides and bottom, was tried and
not taken: it moves the level wherever the top face holds ground, a
false level or not (of those sixteen stations, five whose field
already equalled that of a box holding the hill, `boxup=60`, moved by
up to 20.7 ms), and it left the node above the buried station 9.8 ms
late, since the node above the level still had no time. L10 (sect. 6)
is the test.

**Status: proposed.** Written by the agent on the maintainer's
instruction of 2026-11-16 (his rulings of 15:49 MST: build the
body-wave location code, 3D eikonal travel times, multi-start
absolute and double-difference location, in gabbro). The spec lands
in the same draft pull request as the three tools it specifies, so
the approval ADR 0068 asks for before any code is given in the
maintainer's review of that request; sect. 8 lists what it rules on.

## 1. Three tools, and where they land

The 2023 Kilauea work located the earthquakes of the 7 June swarm in
O'Connell's 3D P model and a phase-only S model with the
maintainer's REV3 `r3_reloc` programs (`tt_lib.py`, `make_tt.py`,
`loc_lib.py`, read in full on 2026-11-16) and the multi-start rule of
his MTUQ script `reloc_multistart.py`. This spec makes them three
tools:

- `ttfield` (C): the first-arrival time from each station to every
  node of a velocity cube with topography, by fast marching through
  the ground with the air masked.
- `hypoloc` (python seam): absolute locations of every event at once
  by weighted Gauss-Newton in those fields, from one start or several.
- `ddreloc` (python seam): double-difference relocation from the
  absolute locations, on the differences of the catalogue's picks.

All three land in the core, CPU only (ADR 0014, 0015). `ttfield` is
C because the march is a loop over tens of millions of nodes per
station. `hypoloc` and `ddreloc` take the seam (ADR 0046): they are a
translation whose value is in staying close to its source, numpy
only; the source's scipy calls (a sparse product and a sparse LU) are
replaced (D5).

## 2. Interface

**The frame.** Every position is in the velocity cube's frame: x and
y in metres on its axes 2 and 3, depth in metres, positive down, on
its axis 1. The tables of a float run are float32, so coordinates are
kept local: a UTM northing of $2.1 \times 10^6$ m holds only to 0.25 m
(D1); a run with double data holds them in double (added 2026-12-04
18:55 MST, issue #195).

**`ttfield`**: the input is the velocity in m/s, n1 = depth, n2 = x,
n3 = y, every spacing positive and finite. `stations=` must be given: float
or double, n1 = 3 (x, y, depth), n2 = stations. `air=` (0), `order=` (2),
`r0=` (10), `fine=` (0, off), `boxh=` (50), `boxup=` (10),
`boxdown=` (60), `r0f=` (3), `frac=` (0.8), `step=` (1), `mem=`.
Output: float (double when the cube or `stations=` is), axes 1 to 3
of the cube sampled every `step=` nodes, the station on axis 4,
seconds. The velocity and `stations=` are
read as float or double (`native_double`) and the fields are computed
in double either way: both float give float, the same bytes as
before, and either double gives the fields as double (added
2026-12-04 17:45 MST, issue #195, where `ttfield` took float only).
The third column of `stations=` is depth, positive down, where
`datavec recs=` (`data-vector-v1.md` sect. 2), a table of the same
shape, reads elevation, positive up. The header key `vertical`, a
quoted string as `epoch<i>` of `rsf-v1.md` is, says which one a table
holds, `vertical="depth"` or `vertical="elevation"`, and `ttfield`
reads `stations=` by it: `"depth"` is read and nothing is said;
`"elevation"` is refused in one sentence that says the table holds
elevation and `ttfield` reads depth (the column is not negated: an
elevation's datum is not the cube's); any other value is refused, the
value named; and a table without the key is read as depth, as before
the key, to the same bytes, with one line on stderr saying it does not
say and was taken for depth. No tool of gabbro writes a station table
today, so its maker sets the key: `keys={'vertical': 'depth'}` in
`gabbro.io.rsf.create`, or `gbput vertical=depth` on a table that
exists (added 2026-12-06 00:55 MST, issue #371, ruled by the maintainer on
2026-12-05).

**Where a depth or an elevation is counted from** (added 2027-01-01 13:57 MST,
issue #713, ruled by the maintainer 2026-12-28 12:43 MST). The key
`vertical` says whether a table holds depth or elevation; the key
`vertical_from` beside it, a quoted string, says what that depth or
elevation is counted from, one of:

- `"ground"`: the ground surface at each point, as a depth below the
  ground;
- `"sealevel"`: mean sea level;
- `"ellipsoid"`: the ellipsoid of the horizontal datum, as heights
  from GNSS are;
- `"datum"`: a level surface whose height in metres above sea level
  is the key `vertical_datum`, a number (the datum of a network or of
  a model, 1000 m for one of Kilauea's catalogues).

The velocity cube may carry the key too, for what its depth axis is
counted from. A table or cube without the key says nothing, and is
read as before, to the same bytes and without a word. Any other value
is refused, naming it and the four; `"datum"` without a finite
`vertical_datum` is refused.

Two inputs of one run that both name a reference must name the same
one (and, for `"datum"`, the same height): where they differ, the
positions of one would be read in the frame of the other, off by the
difference, so the run is refused, naming both inputs and both
references, and saying to shift the depths of one to the other's
reference and set its key with `gb put`. `ttfield` compares
`stations=` and the cube, and writes the reference either names on
its fields; `hypoloc` compares `hypo=`, `ttp=`, `tts=` and `ground=`,
and `ddreloc` those and `pairhypo=`. Both write `vertical="depth"` on
their output, and the reference where an input names one.
`datavec recs=` checks the value and meets no second table. Its maker
sets the key, as for `vertical`: `gbput vertical_from=sealevel` on a
table that exists, or `keys={'vertical_from': 'sealevel'}` in
`gabbro.io.rsf.create`.

**Where the picks come from** (added 2026-12-13 21:40 MST, issue #403). `stalta`
and `pickphase` (`phase-picking-v1.md`) write such a table from a
continuous record: P picks only, for now, with column 4 the time after
the event's first trigger rather than after a catalogue origin time,
so that the origin shift `hypoloc` solves for is the origin less that
start.

**`hypoloc`**: the input is the picks, named: float or double, n1 = 5 (event,
station, phase 0 P or 1 S, travel time in s after the event's
catalogue origin time, uncertainty in s). `ttp=`, `ground=` (the
cube, for its surface) and `hypo=` (n1 at least 3: x, y, depth of
each event's start, one column per event, or one column that is
every event's start, said in one line, #505) must be given; `tts=` or `vpvs=`; `zstarts=`
(none), `catalog=` (y), `tol=` (0.002 s), `maxiter=` (20),
`steptol=` (5 m), `rwfrom=` (3), `biweight=` (4.685), `madfloor=`
(0.1), `below=` (25 m), `maxstep=` (500 m), `h=` (50 m), `air=`
(0), `residout=`, `boot=` (none, sect. 4 item 9). Output: float,
double when the picks, `ttp=` or `tts=` are double (as is
`residout=`; `ground=` and `hypo=` do not decide, #195), n1 = 13
(x, y, depth, origin shift, weighted rms, median absolute residual,
picks with weight, iterations, converged, held at the
ground, start kept, shallowest and deepest near-best depth), n2 =
events.

`hypoloc` refuses, in one line each:

- an event of `hypo=` with fewer than four picks, one for each of its
  unknowns, named with its count (#87, D8);
- an event of `hypo=` whose picks come from fewer than three stations,
  named with the count of its stations (#117, D8);
- a start whose x or y is off the grid of `ttp=`, or whose depth is
  below its last node, named with its event and the axis, and such a
  depth of `zstarts=` (#84);
- an `air=` that is not finite, a `ground=` with no ground above
  `air=`, and a start over a column of `ground=` with no ground, named
  with its event (#85);
- a location that is not finite: no value written is nan or inf (#85);
- a `ttp=` or `tts=` that holds a nan or an inf where an event reads
  it, named with the file, the event, the station and the place, and a
  `vpvs=` that is not finite (#118);
- an `h=` or a `below=` that is not finite, and an `h=` of more than
  half the extent of the fields on an axis, named with the axis (#119,
  D14);
- a `below=` deeper than the fields under every column of `ground=`,
  named with the depth they reach under the ground (#122, D16);
- a negative `boot=`: it is a seed (sect. 4 item 9).

Column 10, held at the ground, is 1 when the solution written is on
the ground limit of its column, the depth of the surface plus
`below=`, or the last depth node of `ttp=` where that would be deeper
(#122), and 0 otherwise: an event that the limit held on the way and
that left it carries 0 (#91).

Column 9, converged, is 0 for an event that starts or ends beside a
column of `ground=` with no ground, however short its last step: sect.
4 item 5 says where that is, since #470 only where the face of such a
column cannot keep its time or a difference from the column's nodes.
The summary line on stderr counts such events (#116).

**`ddreloc`**: the picks as `hypoloc`; `hypo=` (n1 at least 4: x, y,
depth, origin shift) must be given, with `ttp=` and `ground=`;
`tts=` or `vpvs=`; `maxsep=` (2000 m), `maxngh=` (10), `minlnk=`
(8), `niter=` (10), `cut=` (0.5 s), `iterc6=` (4), `iterc4=` (7),
`c6=` (6), `c4=` (4), `wcon=` (100), `damp=` (0.01), `mindt=`
(8), `densemax=` (6000), and `madfloor=`, `below=`, `maxstep=`,
`h=`, `air=` as `hypoloc`; `boot=` (none) and `pairhypo=` (none:
`hypo=`; n1 at least 3, as many events as `hypo=`), sect. 5 item 5;
`pairs=` (none) and `pairsout=` (none), sect. 5 item 6.
Output: float, double when the picks, `ttp=`, `tts=` or `hypo=`
are double (as is `pairsout=`; `ground=`, `pairhypo=` and `pairs=`
do not decide, #195), n1 = 6 (x, y, depth, origin shift, relocated,
rows of weight), n2 = events; the header keys `ddreloc_rms=` and
`ddreloc_pairs=`, and `hypoloc_boot=` and `ddreloc_boot=` with the
seed of a replicate.

`ddreloc` refuses, in one line each:

- an `air=` that is not finite and a `ground=` with no ground above
  `air=`, in the words of `hypoloc`: the model is opened by one
  routine for both tools (#113);
- a location that is not finite: no value written is nan or inf
  (#113);
- a `ttp=` or `tts=` that holds a nan or an inf where an event reads
  it, and a `vpvs=` that is not finite, as `hypoloc` (#118);
- an `h=` or a `below=` that is not finite, and an `h=` of more than
  half the extent of the fields on an axis, as `hypoloc` (#119, D14);
- a `below=` deeper than the fields under every column, as `hypoloc`
  (#122, D16);
- a `hypo=` whose events off the grid of `ttp=`, or over a column of
  `ground=` with no ground, leave no pair of events without one, with
  their count (#112, #229);
- a negative `boot=`, as `hypoloc`, and a `pairhypo=` that holds
  another number of events than `hypo=` (sect. 5 item 5);
- a `pairs=` that is not n1 = 2, holds no row, an index that is not a
  whole number or is outside the picks table, or a row of two picks of
  one event or of different stations or phases; `pairs=` with
  `pairhypo=`; and, in a float run, `pairsout=` with $2^{24}$ picks
  or more, which float32 indices do not hold exactly, before anything
  is written (sect. 5 item 6).

An event of `hypo=` off the grid of `ttp=`, its x or y before the
first or past the last node or its depth below the last node, is not
refused. It is left out of the relocation and written as `hypo=` gives
it, with column 5, relocated, at 0 and column 6, its rows of weight,
at 0 (#112, sect. 5 item 4). So is an event of `hypo=` that is on the
grid over a column of `ground=` with no ground, where no depth is
under the ground (#229). An event left out is in no pair that the tool
finds: `ddreloc_pairs=`, `pairsout=` and the counts of the summary
line hold nothing of it (#229). The summary line on stderr counts the events
relocated and, when there are any, those of `hypo=` off the grid and
those over a column with no ground, apart; the others not relocated
had too few rows of weight.

An event relocated onto a face of the grid of `ttp=`, or onto the
ground limit of its column, is held there: its picks may put it
further, and it is written on the face or on the limit with column 5
at 1 (sect. 5 item 4). The table has no column that says so, as
`hypoloc` has its column 10. The summary line counts such events, when
there are any: those on a face, which is the first or the last node of
x or y or the last depth node, those on the ground limit, and since
#470 (2026-12-14 00:11 MST) those on the face of a column with no
ground, apart. A
reader finds them from the rows: an x or y equal to the first or the
last node of `ttp=`, a depth equal to its last node, or a depth that
is `below=` under the ground surface of its column (#229).

An event relocated whose start, held to the grid, or whose solution is
beside a column of `ground=` with no ground, where sect. 4 item 5 says
that is, is counted by the summary line too, "beside a column with no
ground, relocated": its times and differences read nodes that hold no
travel time (D12). Nothing else of it changes (#229, ruled 2026-12-13).
Since #470 (2026-12-13 23:44 MST) such a column is a face and an event
is beside one only where the face cannot keep it from the column's
nodes (sect. 4 item 5).

The summary line counts the clusters too, when there is more than one:
the connected clusters of the events in the system under the rows in
use at the last iteration, no pair joining two of them (sect. 5 item
3, #429). Each has its own tie of the mean and is written as it is
when run alone. An event in the system with no row in use is one of
them, and is written where `hypo=` gives it.

## 3. The travel times, pinned (`ttfield`)

1. **Ground and air.** A node is air when its velocity $v$ is not
   finite or $v \le$ `air=`. The march runs on the ground alone,
   speed $v$; the air is masked.
2. **The slowness for the start.** $s = 1/v$ on the ground; every air
   node of a column takes the slowness of the column's shallowest
   ground node; a column with no ground takes the median slowness of
   the ground. Read trilinearly, each index clipped to
   $[0, n - 1.000001]$.
3. **One level.** For a station at $p$, the radius $r_0$ is `r0=`
   times the largest spacing $d$, or the depth of the shallowest
   ground node of the station's column (the nearest) less the
   station's depth plus $d_1$, whichever is larger. Every ground node
   at $r < r_0 + 2d$ gets the straight-ray time
   $t_\mathrm{in} = \lvert x - p\rvert \cdot \frac{1}{24}\sum_{q=0}^{23} s(p + u_q (x - p))$,
   $u_q = (q + \tfrac12)/24$; the level is
   $t_c = \min t_\mathrm{in}$ over the ground nodes with
   $r_0 \le r < r_0 + d$, and $\phi = t_\mathrm{in} - t_c$ there,
   $\phi = 1$ elsewhere. The march gives the time $T$ from the zero
   level of $\phi$; the field is $T + t_c$, and $t_\mathrm{in}$ where
   $t_\mathrm{in} < t_c$.

   **Noted 2026-11-29 22:46 MST, issue #82: this start is a limit, and it
   stays.** The straight ray takes no account of what lies between
   the station and a node within $r_0$. It crosses air, since item 2
   gives the air the ground's slowness, and it averages a sharp
   change of velocity where the wave would refract. D11 has the
   numbers (a node behind a wall 17.5 ms earlier than any path in the
   ground; 30.1 ms between two fields on one path under a slow layer)
   and what to do where relief or such a change lies within $r_0$ of
   a station: a smaller `r0=`, or the two levels of item 4.
4. **Two levels** (`fine=` $h_f > 0$). A box about the station,
   $x_i = p_x + (-b h_f + i\thinspace h_f)$ for $i \le 2b$ with $b$ = `boxh=`,
   the same in y, and depths from $p_z$ less `boxup=` fine spacings
   down by $h_f$ to $p_z$ plus `boxdown=` of them, samples item 2's
   slowness and the ground indicator trilinearly, ground where the
   indicator is at least one half, and is solved by item 3 with $r_0$
   from `r0f=` and the box's own column. The coarse level is
   $\phi = \tilde t - t_c$ at the coarse ground nodes inside the box
   less $h_f$ on every side, $\tilde t$ the box's time read
   trilinearly (an unreached node of the box read as its latest time).
   Where ground lies above the box, one coarse layer joins them, the
   deepest at or above the box's top less $h_f$: each of its ground
   nodes inside the box's sides less $h_f$ and directly over one of
   those nodes takes $\tilde t_a$, the box's time read at the node,
   or read at the top face under it plus its height above that face
   at its own slowness, and $\phi = \tilde t_a - t_c$.
   $t_c$ is `frac=` times the earliest box time on its sides and
   bottom, or the earliest $\tilde t_a$ if that is earlier, so that
   no node inside the level has ground above it without a time (#80).
   The field is the coarse march plus $t_c$, and $\phi + t_c$ where
   $\phi < 0$. A station whose box's spacing rounds to 0 at its
   coordinates, or one of whose nodes lies past the largest double, is
   refused and named before the box is read (#720).
   *Added 2026-12-29 23:15 MST, on the maintainer's instruction of 2026-12-29
   ("fix the five noticed issues").* The box holds $2b + 1$ nodes
   across and `boxup=` $+$ `boxdown=` $+ 1$ down. Both were computed
   in int, which overflowed past about $10^9$, and the box's bytes
   (50 a node) in int64, which overflowed past about
   $9.2 \times 10^{18}$. A box with more than 2147483647 nodes on an
   axis is refused before the cube is read, in one line:

       ttfield: boxh=1100000000, boxup=10 and boxdown=60 make a near-field box of 2200000001 nodes across and 71 down: the box is boxh= fine= spacings to each side, boxup= above and boxdown= below, each axis must hold at most 2147483647 nodes, and the whole box must fit mem= (fine= in the manual)

   *Changed 2026-12-29 23:49 MST, on the same instruction.* The box's nodes,
   $(2b + 1)^2$ (`boxup=` $+$ `boxdown=` $+ 1$), are held as the
   cube's are to the marcher's heap indexes, at most 2147483647,
   checked in int64 with the axis lengths before the cube is read:

       ttfield: boxh=3000, boxup=10 and boxdown=60 make a near-field box of 6001 by 6001 by 71 nodes, more than the marcher's heap indexes (2^31): the box is boxh= fine= spacings to each side, boxup= above and boxdown= below; give a smaller box (fine= in the manual)

   The box's bytes are computed and held to `mem=` in double. Where
   the box is what passes the budget (the cube alone fits it), or is
   half or more of what is needed, the memory line names it:

       ttfield: the cube and its near-field box need about 14.2 GB, the box 14.2 GB of it, more than the 1.1 GB budget; raise mem=, or give a smaller box (boxh=, boxup=, boxdown=) or a coarser cube (fine= in the manual)

   and elsewhere, a run without `fine=` among them, it is the line it
   was, `ttfield: the cube needs about ... GB, more than the ... GB
   budget; raise mem= or use a coarser cube`. Every other run is the
   same to the byte.
5. **The march.** Fast marching (Sethian 1996) with `order=2`'s
   second-order upwind stencil (Sethian 1999), the axes visited
   depth, y, x. The start freezes every node next to a sign change of
   $\phi$ at the distance $1/\sqrt{\sum_k \delta_k^{-2}}$, with
   $\delta_k$ the nearest crossing on axis $k$, divided by the node's
   speed, and a node where $\phi = 0$ at zero. A crossing is counted
   between the node and a neighbour of the other sign,
   $\delta_k = h_k \phi_i/(\phi_i - \phi_n)$. On an axis whose
   spacing is less than the largest of the three, a node that is
   being frozen is also walked from, each way, to the first node $m$
   steps along whose sign is the other, the crossing placed linearly
   in the cell that brackets it,
   $\delta_k = h_k (m - 1) + h_k \phi_{m-1}/(\phi_{m-1} - \phi_m)$;
   a walk ends without a crossing at the grid's edge or at air, and
   on cubic cells no axis is walked (#83). An axis without a crossing
   is left out of the sum. Both sides of the level are marched in one
   heap with unsigned times. Along an axis, the earlier frozen
   neighbour $n$
   gives the first-order term; the node two steps beyond it gives the
   second-order one when it is frozen and no later than $n$ (its time
   negated when it lies across the level from $n$ or from the node);
   a second-order value found on one side is kept when the other
   side's neighbour is earlier (D2). When a node freezes, its six
   neighbours are updated, and so are the nodes two steps from it
   that are on the front. An update whose discriminant is not
   positive falls back to first order (D3).
6. **The air filled.** Every air node above a column's shallowest
   ground node takes that node's time plus the height between them at
   its slowness. Any other node without a time takes the field's
   largest time, and stderr counts them (D4).

## 4. The absolute locations, pinned (`hypoloc`)

1. **The interpolant.** Times are read trilinearly from the fields
   as in sect. 3 item 2; the gradient by central differences of `h=`
   metres on the interpolant, $(T(u + h) - T(u - h))/(2h)$ along each
   axis $u$, with two exceptions. Where the upper point of the
   vertical difference would be above the ground surface, that is
   where the event's depth $z$ less $h$ is less than the depth $z_s$
   of the shallowest ground node of its column (the nearest, the
   surface of item 3's limit), the derivative with depth is one-sided,
   from the event's own point and the point `h=` below it:
   $(T(z + h) - T(z))/h$ (#81, D10). And where a point of a central
   difference would be off the grid of the fields, before the first
   node of its axis or past the last, the derivative along that axis
   is one-sided, from the event's own point and the point `h=` from it
   on the grid: $(T(u) - T(u - h))/h$ past the last node,
   $(T(u + h) - T(u))/h$ before the first (#84, D12). Where both rules
   would apply to the derivative with depth, the first does. A column
   of `ground=` with no ground is a face too, in both tools (#470):
   where one point of a difference along x or y would read a node of
   such a column, a corner of its cell weighed by more than
   $10^{-9}$, and the other point would not, nor be off the grid, the
   derivative along that axis is one-sided from the event's point and
   that other point. Where both points would read one, or one would
   and the other is off the grid, the difference is as above, and the
   event is beside the column (item 5). Elsewhere
   the differences are central. S times are `tts=`'s, or `vpvs=` times
   P. `ttfield` writes no nan and no inf (D4): a time or a derivative
   that is not finite, wherever an event reads one, stops the run in
   one line that names `ttp=` or `tts=`, the event, the station and
   the place (#118, D14). `h=` is finite, positive, and at most half
   the extent of the fields on each axis, so that from any position a
   point `h=` away is on the grid on one side at least (#119, D14).
2. **The unknowns** are each event's position and origin shift; the
   residual of pick $k$ is $r_k = t_k - T_k(x) - \tau$, its weight
   $w_k = 1/\sigma_k$. Four unknowns need four picks: an event of
   `hypo=` with fewer is refused (#87, D8). They need three stations
   too, two leaving a circle whatever the count of their picks: an
   event whose picks come from fewer is refused (#117, D8).
3. **The step.** Weighted Gauss-Newton on all events at once: the
   $4 \times 4$ normal equations of each event, the position columns
   in s/km, damped by $10^{-12}$ of their trace (and $10^{-30}$). A step
   longer than `maxstep=` is shortened to it; a step that would cross
   a face of the grid of the fields is shortened along itself to the
   face, and an event already on a face keeps the part of its step
   along the face (#84); a step along which the event's time would read
   a node of a column with no ground is shortened along itself to the
   face of the column, where it would first read one, and an event
   already on that face keeps the part of its step along it (#470),
   where until then a step that would end over such a column was
   halved, at most five times, and then not taken (#85); an event not
   clear of such columns, one beside them for which item 8 found no
   face, is kept off them, its step cut where it would first be over
   one; a step that would cross the ground surface less `below=` is shortened
   along itself, and an event already on that limit keeps its
   horizontal and time step; a step that raises the event's weighted
   misfit is halved, at most five times. After the step, an event
   above the limit is put on it. `below=` is finite (#119). The limit
   is never under the last node of the fields: in a column where the
   ground surface less `below=` would be deeper than that node, the
   limit is the node itself, so that no rule of this item moves an
   event off the grid (#122, D16). A `below=` that would put the limit
   under that node in every column is refused (D16).
4. **The reweighting.** From iteration `rwfrom=`, the weights are
   $w_k\thinspace B(w_k r_k - m_e;\ c\thinspace\max(\mathrm{MAD}_e, \mu))$, $B$ Tukey's
   biweight, $m_e$ and $\mathrm{MAD}_e$ the median and the normalised
   median absolute deviation (1.4826) of the event's weighted
   residuals, $c$ = `biweight=`, $\mu$ = `madfloor=`.
5. **Convergence.** An event has converged when its full step, before
   any cap or halving, is shorter than `steptol=` after iteration
   `rwfrom=`; it then stops moving. The run ends at `maxiter=`. An
   event whose picks put it past a face of the grid is held on the
   face by item 3 with a full step that stays long: it does not
   converge, and is written on the face (#84). Nor does an event whose
   picks put it past the face of a column with no ground: it is held
   on the face (#85, #470). An event that starts or ends beside a
   column with no ground is not marked converged either, and nothing
   else of it changes (#116, D12). Beside means, since #470, that the
   time at the position reads a node of such a column, a corner of its
   cell weighed by more than $10^{-9}$, or that a difference along x
   or y reads one where no one-sided difference of item 1 fits: a
   start for which item 8 found no face, or ground between two such
   columns narrower than the difference. Until #470 it meant any
   position whose own cell, or the cell of a point `h=` from it along
   x or y on the grid, has a corner over such a column, one node
   spacing plus `h=` from it along an axis. It is tested on the start, once it is
   put on the ground limit, and on the solution, for each start that
   is run; with several starts, a start so flagged counts in item 6 as
   one that did not converge.
6. **Several starts.** With `zstarts=`, items 3 to 5 run from each
   depth at the table's x and y, and from the table's own depths
   unless `catalog=n`, last. Each event keeps the start whose
   solution converged with the lowest median absolute residual of
   all its picks (an unconverged one only when none converged), the
   first such in the starts' order; the starts within `tol=` of that
   residual, converged ones only when the kept one converged, bound
   the systematic depth range.
7. **Held at the ground.** Column 10 is set when the run ends, from
   the solution written: 1 where the event's depth is the ground limit
   of its column, the depth of the column's shallowest ground node
   (the nearest column) plus `below=`, or the last node of the fields
   where that would be deeper (#122), and 0 otherwise. An event that
   the limit held on the way and that left it carries 0 (#91).
8. **Where a start may lie.** A start is on the grid of the fields or
   above it. An x or y before the first or past the last node of
   `ttp=`, or a depth below its last node, is refused, in `hypo=` (the
   depth unless `catalog=n`) and in `zstarts=`; a coordinate within
   the rounding of the float table of a face is on it. A start above
   the ground, above the grid's first depth node included, is put on
   the ground limit, the limit of item 3 (#84). A start over a column
   of `ground=` with no ground is refused (#85). A start whose time
   reads a node of such a column, one in a cell of the fields with a
   corner over one, is put on the face of the column: the nearest
   point in x and y of a cell within two cells of its own whose four
   corners hold ground, and then on the ground limit if it is above
   it. One with no such cell near stays, beside the column (item 5,
   #470).
9. **A bootstrap replicate.** With `boot=` $s$, each event's $n_e$
   picks, in the order of the table, are drawn $n_e$ times with
   replacement by numpy's default generator seeded with $s$, the
   events in order, and pick $k$ is counted $m_k$ times (0 when not
   drawn), as $m_k$ copies of the pick: its weight becomes
   $\sqrt{m_k}/\sigma_k$, and the median and the deviation of item 4
   (of $r_k/\sigma_k$) and the residual of item 6 are taken over the
   drawn picks, each $m_k$ times. Run on the picks written out $m_k$
   times each, items 1 to 6 give the same solution (L21).

## 5. The double difference, pinned (`ddreloc`)

1. **The pairs.** In the order of the events, each event takes its
   neighbours by distance up to `maxngh=` within `maxsep=`, skipping
   those that share fewer than `minlnk=` station-phase picks; each
   shared pick is a row, the difference of the two picks, weighed
   $1/\sqrt{\sigma_a^2 + \sigma_b^2}$. An event that is out of the
   system from the start (item 4) is no neighbour and takes none: it
   is in no pair, it takes no place among the `maxngh=` of another
   event, and no row of its picks is made (#229).
2. **The iterations.** Before `iterc6=`, rows with a residual over
   `cut=` are left out; then the biweight of the weighted residual
   about its median with a cutoff of `c6=` (until `iterc4=`) or
   `c4=` normalised median absolute deviations, floored at
   `madfloor=`. An event with fewer than `mindt=` rows of weight
   leaves the system for that iteration.
3. **The system.** The rows' derivatives in s/km, by central
   differences of `h=` on the interpolant, without the exceptions of
   sect. 4 item 1 at the ground surface and at the faces of the grid
   (D10, D12, D17), but with its exception at a column with no
   ground, one-sided there as in `hypoloc` (#470); for each connected
   cluster of the events in the system, four rows of weight `wcon=`
   times the median row weight of the system tying the sum of the
   changes of the cluster's events to zero; a damping of `damp=` times
   the median row weight; solved through its normal equations, dense
   up to `densemax=` unknowns, by conjugate gradients to a relative
   residual of $10^{-12}$ above (D5). The tie is a weighted row, not
   an exact constraint (D6). The clusters are those of the iteration:
   the rows in use in it, those with weight between two events in the
   system, join those events into connected clusters, and a pair of
   item 1 whose rows have no weight, or one of whose events has left
   the system, joins nothing. With one cluster the rows are the four
   of one tie for every event in the system, as before #429; with
   several, each cluster keeps the mean of its own events, as it does
   run alone. An event in the system with no row in use is a cluster
   of one: its tie and the damping hold it, and its change is zero
   (#429, D6). The clusters of the last iteration are counted in the
   summary line when there is more than one (sect. 2). A time
   or a derivative that is not finite stops the run as in sect. 4 item
   1; until #118 a row that read one lost its weight without a word.
   `h=` and `below=` are held as in sect. 4 items 1 and 3 (#119).
4. **The steps** are capped, held to the grid of the fields and kept
   below the ground as in sect. 4 item 3, the origin shift scaled with
   the position. A step longer than `maxstep=` is shortened to it; a
   step that would cross a face of the grid is shortened along itself
   to the face, and an event already on a face keeps the part of its
   step along the face (#112); a step along which the event's time
   would read a node of a column with no ground is shortened along
   itself to the face of the column, and an event on that face keeps
   the part of its step along it, as in sect. 4 item 3, that face
   being a face of the grid in all that follows (#469, #470); a step
   that would cross the ground
   limit is shortened along itself, and after the step an event above
   the limit is put on it. The limit is that item's, never under the
   last node of the fields (#122). Each rule is applied to an event's
   step after the system is solved and after the cap of `maxstep=`.
   What the two rules cut from the steps of a cluster's events (item
   3), the origin shift with them, is given back: its sum is added in
   equal shares to the steps of the events of that cluster whose step
   they did not cut, so that the tie of item 3 holds on the steps
   taken, and a cluster whose every step was cut gets nothing back
   (#229, D17). The share is added after the two rules, and after the
   step, as before, an event past a face is put on it and one above
   the limit on the limit; what that moves is not given back. A share
   turns no step against itself: where it would, the share of that
   event is shortened until its step stops along its own direction.
   The step and its share are then held to `maxstep=`, shortened along
   themselves, the origin shift with them; what either takes from a
   share is not given back, so the tie holds on the steps taken only
   where neither binds (2026-12-13 23:03 MST, D17). Before
   #229 a step that was cut was no longer the one the tie balanced
   (D17). An event in the system
   at the end whose position is on a face of the grid (the first or
   the last node of x or y, or the last depth node), or else on the
   ground limit of its column, a coordinate within the rounding of the
   float table of a face or of the limit being on it, is held there:
   it is written there as relocated, and the summary line counts it,
   the faces and the limit apart (sect. 2, #229). So is an event on
   neither whose position is on the face of a column with no ground:
   its time reads no node of one, and a point the rounding of a float
   table from it along x or y does; the line counts it apart (#470).
   An event out of the
   system at the end keeps its absolute position and shift. An event
   that `hypo=` gives off the grid of the fields is out of the system
   from the start: it is in no pair that item 1 finds (#229), the rows
   that `pairs=` gives of it carry no weight in any iteration, it is
   not relocated, and it is written as given (#112, D17). Off the grid
   is as in sect. 4 item 8: an x or y before the first or past the
   last node of `ttp=`, or a depth below its last node, a coordinate
   within the rounding of the float table of a face being on it. An
   event above the grid's first depth node is above the ground and is
   put on the ground limit. An event that `hypo=` gives on the grid
   over a column of `ground=` with no ground, the nearest column as in
   sect. 4 item 1, is out of the system from the start in the same
   way, and written as given: no depth there is under the ground
   (#229). Where no pair is left without an event off the grid or over
   such a column, the run is refused (sect. 2). `ddreloc` keeps an
   event off a column with no ground as `hypoloc` does (#469,
   2026-12-13 23:44 MST), where until then a step that took an event
   over one was taken (#85, D12). An event of `hypo=` whose time reads
   a node of such a column, over ground, is put on the face as a start
   of `hypoloc` is (sect. 4 item 8), and the move is given back to its
   cluster in the first iteration, as a cut is; after a step, an event
   that a share took past such a face is put on it, and what that
   moves is not given back (#470). An event relocated whose start, so
   placed, or whose solution is beside such a column, as sect. 4 item
   5 says, is counted in the summary line, and nothing else of it
   changes (sect. 2, #229). An event that ends at a depth
   that is not finite is not written: the run is refused (sect. 2,
   #113).
5. **A bootstrap replicate.** With `boot=` the counts $m$ are those
   of sect. 4 item 9 under the same seed (the same picks give the
   same counts in both tools); the row of picks $a$ and $b$ weighs
   $\sqrt{m_a m_b}/\sqrt{\sigma_a^2 + \sigma_b^2}$, its $m_a m_b$
   copies, and counts $m_a m_b$ times in item 2's median and
   deviation, of its residual over $\sqrt{\sigma_a^2 + \sigma_b^2}$;
   0 leaves it out. With `pairhypo=` item 1 runs on
   those positions in place of `hypo=`'s; `hypo=` stays the start.
   The bootstrap of a relocation is then one `hypoloc` and one
   `ddreloc` per seed, the latter with `pairhypo=` the full-data
   `hypoloc` table; the spread of the replicates is the caller's.
6. **Given rows.** With `pairs=` (float or double, n1 = 2: pick $a$, pick $b$,
   indices into the picks table) the rows are those, in that order,
   and item 1 is not run (`maxsep=`, `maxngh=`, `minlnk=`,
   `pairhypo=` unused; `pairhypo=` with it is refused). A row's two
   picks must be of two events and of one station and phase; a pair
   is the two events of its rows, counted in `ddreloc_pairs=`. With
   `pairsout=` the rows used, found or given, are written in that
   layout, so the rows of one run can be given to another with rows
   added: float, exact below $2^{24}$ picks, or double in a double run
   (#195), exact for any count.

## 6. Verification, the plan this spec is

`tests/tools/test_reference.py`, numpy constructions written from
this spec, and `tests/tools/parity_location.py` for the source:

- **L1, exact times**: a station on a flat ground under masked air,
  a constant 3000 m/s and $v = 2000 + 0.6 h$ m/s, against $R/v$ and
  $\cosh^{-1}(1 + g^2 R^2/(2 v_s v_r))/g$ at 200 points 0.8 to 1.6 km
  away and 0.4 to 1.5 km deep on a 50 m grid, one level and two:
  every time within 5 ms and 2 per cent. (The source's gate held 5 ms
  and 0.3 per cent at 1.5 to 10 km on its grid; the error of the
  march from a station on a masked free surface is largest near it.)
  The air above the station holds the ground's time plus the height
  at its slowness.
- **L2, storage**: `step=4` is every fourth node of the full field.
- **L3, exact recovery**: picks read from the fields at nodes, so a
  node is an exact solution; three events found within 0.5 m and
  0.1 ms from starts 150 m off on each axis, every pick weighed. The
  events are 450 to 900 m deep on a 50 m grid, and that is where the
  0.5 m holds: an event 150 m deep or more. Nearer the ground surface,
  or on a plane of nodes of a coarser grid, the defaults find an event
  to one or two metres, a stated limit (#95, D13).
- **L4, several starts**: the same with two start depths added; the
  near-best depth range holds the depth within 1 m.
- **L5, the double difference**: five events from starts 40 m off
  with zero mean: every one within 1 m.
- **L6, refusals**: a station over air, a station whose start reaches
  no ground, a missing `stations=`; S picks without `tts=` or
  `vpvs=`; a station beyond the fields; no pair sharing `minlnk=`.
- **L7, parity with the source** (`parity_location.py`, by hand: it
  needs the source tree and scikit-fmm). On a 48 by 44 by 40 cube of
  25 m with a hill, a ridge and noise, three stations off node, one
  level and two: every one of the 253440 stored nodes equal after
  rounding to float32, 2026-11-16. Forty events, 24 stations, 1624
  picks with noise and 4 per cent outliers, six starts: the absolute
  positions within $6.1 \times 10^{-5}$ m (float32 output) and the
  shifts within $1.8 \times 10^{-9}$ s, the same start and convergence
  for all forty, the depth range within $3 \times 10^{-5}$ m; the
  double difference within $6.5 \times 10^{-5}$ m, the same forty
  relocated. **Changed 2026-11-30 12:45 MST** (#84): the first of the
  six starts was 2000 m deep, 650 m below the last node of the
  script's cube at 1350 m. With the build of main every event stayed
  there, 37 of the 40 marked converged, with a median misfit of
  0.082 s against 0.016 s from the other starts; no event kept that
  start and none counted it near-best, so the five starts on the grid
  give the output of the six but for the index of the start kept, one
  less (checked on the script's inputs, the picks' times read by
  `hypocore`). `hypoloc` now refuses that depth, and the script runs
  the five. The parity with the source was not run again: it needs the
  source tree. **Changed 2026-12-06 07:38 MST** (#429): the tie is one
  for each connected cluster of the rows in use (sect. 5 item 3). The
  tools' side of the script was run again on its draws, the picks'
  times read by `hypocore` as above, with the tree before the change
  and with it: 252 pairs, the forty events one cluster in each of the
  twenty iterations, and the forty rows that `ddreloc` writes the same
  to the byte. The parity with the source was not run again.
  **Changed 2026-12-13 21:37 MST** (#229): what the faces and the
  ground limit cut from a step is given back to the cluster (sect. 5
  item 4). The tools' side was run again on its draws with the tree
  before the change and with it: no step of the forty events is cut in
  the twenty iterations, and the rows that `hypoloc` and `ddreloc`
  write are the same to the byte.
  **Changed 2026-12-13 23:39 MST** (issue #468): the parity with the
  source run again, on the build of `f2d24bf3` with `make`. The
  fields: every one of the 253440 stored nodes equal, one level and
  two, as before. The locations: the absolute positions within 1.56 m
  and the shifts within $6.2 \times 10^{-4}$ s, the same start for 34
  of the forty and the same convergence for all forty, the depth range
  within 1.88 m; the double difference within 0.106 m, the same forty
  relocated. One ruled change explains all of it: #81 (ruled
  2026-11-29 21:58 MST, use the published, the derivative taken from
  points in the ground), made by #94 in `8c54bde8` (D10). Where the
  upper point of the central vertical difference would be above the
  ground, `hypoloc` takes the one-sided difference and the source the
  central one. The script's fourth start, `zstarts=` -500, is above
  the ground limit of every column and is put on it, so every event
  runs once from within `h=` of the surface: D10's "for events that
  stay deeper" does not describe these inputs. The 22 events that keep
  another start on both sides are found as on 2026-11-16, within
  $6.1 \times 10^{-5}$ m and $1.1 \times 10^{-9}$ s. The 12 that keep
  that start on both sides are 0.40 m apart in the median and 1.56 m
  at most, both converged, by paths that part at the first step. The
  6 others keep different starts, that start on one side; the two
  starts' median absolute residuals in the source's run are within
  0.13 ms of each other (`tol=` is 2 ms). `ddreloc` keeps the central
  difference ((d) of D10): its difference is that of the positions it
  starts from. Found by building each merge of the first-parent
  history that changed `hypocore.py`, `hypoloc.py` or `ddreloc.py`
  after `9ce182a8`, and the three commits of #94, and running the
  script at each, the travel times equal at every one: `5ef39ac4`, the
  parent of `8c54bde8`, gives the figures of 2026-11-16 to the last
  digit, and `8c54bde8` and every later build the figures above to the
  last digit. The later changes, #84, #91, #112 and #122 (#228), #429
  and #229 among them, move none of them: the rows the two tools write
  at `f2d24bf3` are those of `218c1851`, the merge of #94, to the
  byte, but for column 10 in 14 rows (#91), which the script does not
  compare. With `--onesided` the source's absolute step takes D10's
  rule and its double difference stays central, as `ddreloc`'s: the
  absolute positions agree within $6.1 \times 10^{-5}$ m and the
  shifts within $1.6 \times 10^{-9}$ s, the same start and convergence
  for all forty, the depth range within $3.0 \times 10^{-5}$ m, the
  double difference within $6.6 \times 10^{-5}$ m, the same forty
  relocated; the build of `5ef39ac4` against `--onesided` gives 1.56 m
  and 34 of 40 again. No fault was found.
- **L8, real data.** The fields: eight of the 207 stations (rows 0,
  1, 50, 100, 120, 150, 200, 206) on the 25 m Kilauea cube on gpu2,
  2026-11-16, two levels, stored every fourth node, against the
  production fields of `make_tt_c.py` and `make_tt_d.py` (scikit-fmm
  through `tt_lib`), 901120 stored nodes each. P in Vp 135
  (`c135_p`): every node within 0.24 ms, 18 to 95 per cent of them
  equal, 59 updates fell back. S in the phase-only Vs (`p5c_s`, the Vs
  built by the Kilauea flow's own rule): every node within 3.0 ms, at
  most 37 nodes of a station over 1 ms, 4118 updates fell back (D3).
  The positions differ from the production run's by the frame (local
  here, UTM there), which moves the last bits of the near-field box.
  Eight fields of $220 \times 512 \times 512$ nodes took 253 s on 8
  threads, about 250 s a field, as scikit-fmm's 185 s. The
  relocation of the swarm by the Kilauea flow at full size, against
  the production catalogue: not yet run.
- **L9, the ground limit** (#81): the three events of L3 from the x
  and y of its starts, at the ground surface (depth 0) and on the
  limit 25 m under it, with the defaults: every one within 0.5 m and
  0.1 ms, converged (0.03 m and 0.001 ms at most, 2026-11-29; with
  the central difference all three stayed on the limit, 425 to 876 m
  off).
- **L10, ground above the box** (#80, 2026-11-29): a station 150 m
  deep in a cube of 3000 m/s that is all ground, 41 nodes of 50 m a
  side, two levels with the default box, whose top lies 50 m under
  the cube's: every node within 5 ms of $R/v$. It is 3.98 ms at most,
  and 0.0496 s at the node 150 m above the station; before the change
  114.93 ms and 0.1649 s.
- **L11, cells that are not cubic** (#83, 2026-11-29): the constant
  model of L1 with its depth spacing, then its x spacing, at 10 m and
  the other two at 50 m, on one level and on two with the default
  box: the times at L1's 200 points within 5 ms and 2 per cent of
  $R/v$. They are 1.30 and 1.76 ms at most with the depth refined,
  3.76 and 2.08 ms with x; before the change 8.07, 7.87, 8.13 and
  7.02 ms.
- **L12, the faces of the grid** (#84, 2026-11-30): on L3's cube,
  whose x and y end at 2000 m and whose depth ends at 1900 m. A start
  90 m past the last x node, 60 m before the first y node or 90 m
  below the last depth node, and a depth of `zstarts=` below it, are
  each refused in one line that names the event and the axis. Five
  events with exact picks, on the x face, on the bottom, on a corner,
  and one node from the face and from the bottom, from starts 100 to
  150 m off on each axis inside the grid: every one within 0.5 m,
  converged, none off the grid. They are found to 0.00 m; before the
  change the first three ended 0.98, 4.82 and 15.77 m off, off the
  grid, marked converged. An event 100 m past the x face, its picks
  read from the fields of a cube four nodes wider: held at x = 2000 m
  and not marked converged, the summary line counting one converged of
  two; before the change it ended at x = 2093.7 m, marked converged.
- **L13, no ground** (#85, 2026-11-30): a cube of 31 nodes of 100 m a
  side with a band of three columns of NaN across it at x = 1400 to
  1600 m, six stations on each side. A start over the band is refused
  in one line that names the event. From a start across the band from
  its picks' stations, whose steps head over it, every value written
  is finite and numpy warns of nothing; the event stays over ground, x
  under 1350 m, not marked converged, and the event started on its own
  side is found within 0.5 m. Before the change the first was written
  with depth = inf, converged. `air=nan` and `air=1e9` are each
  refused in one line.
- **L14, fewer picks than unknowns** (#87, 2026-11-30): an event with
  two picks, one with three and one with none, each refused in one
  line that names the event and its count; an event with four P picks
  at four stations is located.
- **L15, held at the ground** (#91, 2026-11-30): with `below=200`, an
  event 600 m deep from a start at the ground surface, which the limit
  holds first: found within 0.5 m, converged, column 10 = 0, where it
  was 1 before the change. An event 100 m deep, above the limit, ends
  at 200 m with column 10 = 1.
- **L16, `ddreloc` and a `ground=` without ground** (#113,
  2026-11-30; #229, 2026-12-05): on L5's inputs, `air=nan` and
  `air=1e9` are each
  refused in one line, in the words of `hypoloc`; before the change
  both ran and wrote every depth as inf. With no ground in the one
  column of `ground=` that a step takes event 0 to, from a start 30 m
  away over the next column, the run is refused, the event named, and
  nothing is written; before the change that event was written with
  depth = inf, relocated. Until #229 the column was the one under
  event 0 of `hypo=`. Since #469 and #470 (2026-12-13 23:44 MST) the
  run is taken and says one line: the start, whose time read that
  column's nodes, is put on its face, and the event is held there,
  50.5 m from its node, written relocated, every value finite, the
  other four 7.2 to 7.8 m off. Since 2026-12-14 00:11 MST (#470) the
  line counts it and the two others written on that face, "3 held on
  the face of a column with no ground". With no ground in that column (#229,
  2026-12-05), and the start errors of the other four of zero mean,
  the run is taken and says one line: event 0 is written as given with
  columns 5 and 6 at 0, the
  line counts 4 of 5 relocated and one of `hypo=` over a column with
  no ground, from the 6 pairs and the 96 differential times of the
  other four, which are within 1 m of their planted
  hypocentres; before #229 the run was refused at the last guard,
  after a warning of numpy. With no ground under every event of
  `hypo=`, and with two of those five given below the last node as
  well, the run is refused in one line that counts the five and names
  the kinds, and nothing is written; before #229 the first was refused
  at the last guard and the second ran, exit 0. Beside a column with
  no ground (#229, 2026-12-13 22:24 MST): the run with no ground in
  the one column under event 0 of `hypo=` counts the other three
  within 50 m of it, "3 beside a column with no ground, relocated";
  since #470 they are on its face, their differences one-sided there,
  and none is counted. L3's
  cube with no ground at x of 400 m or less, stations at x of 650 m or
  more, two events at x = 450 m and three at 600 and 650 m, their picks
  read from the fields at the nodes, from the starts of L5: all five
  relocated, and the line ends "2 beside a column with no ground,
  relocated", the two whose start or solution lies under x = 500 m,
  one node spacing plus `h=` from the last such column; before, it
  said nothing of them. The same events on the cube all ground: no
  event counted, every one within 0.01 m [control]. Since #470
  (2026-12-13 23:44 MST) the five are relocated within 0.01 m of where
  they are and none is counted, as on the cube all ground, where they
  were 9.1 to 14.8 m off; `hypoloc` on the same picks from the same
  starts is in L20.
- **L17, fields that hold a nan or an inf** (#118, 2026-11-30): L3's
  fields with a block of nan, then of inf, about event 0 and its
  start, and L3's S fields with the nan: `hypoloc` refuses each in one
  line that begins with the file and names event 0, and writes
  nothing; before the change each ended in a traceback. `vpvs=inf` is
  refused in one line. L5's fields with the nan about its cluster, in
  every field and in one of the eight: `ddreloc` refuses each in the
  same line; before the change the first was refused for another cause
  and the second ran, exit 0.
- **L18, an `h=` or a `below=` that is not a length** (#119,
  2026-11-30): on L3's inputs, whose fields are 2000 m along each
  axis, `h=inf`, `h=nan`, `h=1e30`, `h=1001`, `below=inf` and
  `below=nan` are each refused by `hypoloc` in one line, the two
  finite ones with the 2000 m and the axis; `h=1000` is taken. On L5's
  inputs `ddreloc` refuses `h=inf`, `h=1e30`, `h=1001` and `below=inf`
  in the same lines. Before the change every one of them ran, but
  `h=nan`, refused as not positive, and `hypoloc`'s `below=inf`,
  refused by the last guard in three lines.
- **L19, picks at fewer than three stations** (#117, 2026-12-01): on
  L3's inputs, an event with P and S at two stations, and one with
  four picks at one station, each refused in one line that names the
  event and the count of its stations; before the change both ran,
  marked converged. An event with P and S at three stations is found
  within 0.5 m, converged.
- **L20, beside a column with no ground** (#116, 2026-12-01): on L13's
  cube, east of its band, whose nodes are read up to x = 1750 m. An
  event 400 m from the band started 140 m from it, at x = 1740 m:
  found within 0.5 m and not marked converged, where it was marked
  converged before the change. An event one node from the band,
  started 300 m from it: not marked converged, before the change and
  after it, and counted. An event and a start clear of the band: found
  within 0.5 m, converged. The summary line says one converged and two
  beside a column with no ground. Since #470 (2026-12-13 23:44 MST) the
  band is a face: the three events are found within 0.5 m and marked
  converged, the one that ends on the face of the band 0.001 m off,
  where it was 17.0 m, and the summary line counts none. The case of
  #470, run in `test_ddreloc` beside L16's: `hypoloc` finds the five
  events of L16 on and near the face at x = 450 m within 0.01 m,
  converged, and counts none, as on the cube all ground [control],
  where it wrote the two on the face 18.3 and 15.0 m off, not
  converged.
- **L21, the bootstrap** (`test_locboot`, 2026-11-30): the three events of L3
  with 10 ms of noise and every seventh pick 150 ms late, three starts:
  `hypoloc boot=7` gives, within 1 mm and 1 us and with the same
  start, the solution of the same run on the drawn picks written out
  as often as drawn (counts made in the test from item 9's text), and
  not the full-data one; `ddreloc boot=7` on the exact picks of L5
  gives the planted events within 1 m; with `pairhypo=` moving one
  event 5 km off, that event has no pair and keeps its start (6 pairs
  against 10); a `pairhypo=` of another length and a negative seed
  are refused.
- **L22, given rows** (`test_locpairs`, 2026-11-30): on the five events of L5
  with 5 ms of noise, the 160 rows `pairsout=` writes, given back
  with `pairs=`, give the same relocation to the bit; the rows
  without the fifth event leave it at its start (6 pairs); a row of
  one event, of two stations or beyond the table, a table of n1 = 3,
  and `pairs=` with `pairhypo=` are refused.
- **L23, a `below=` deeper than the fields** (#122, 2026-12-03): on
  L3's inputs, whose ground is at depth 0 and whose last node is
  1900 m deep. `below=5000` and `below=1901` are each refused in one
  line that gives the 1900 m the fields reach under the ground. Before
  the change the events were written 5000 m and 1901 m deep, and with
  `below=5000` all three were marked converged, after a warning of
  numpy. With `below=1500`, a limit on the grid, every event is
  written 1500 m deep, before the change and after it. With
  `below=1700` and a `ground=` whose surface is 500 m deeper over the
  events than elsewhere, so that the fields reach 1400 m under it
  there and 1900 m elsewhere, the run is taken: every event is written
  1900 m deep, on the last node, held at the ground (column 10 = 1)
  and not marked converged, and numpy warns of nothing.
- **L24, `ddreloc` and the faces of the grid** (#112, #122,
  2026-12-03; #229, 2026-12-05): on L5's inputs, whose fields end at x
  and y of 2000 m and 1900 m deep. With event 3 of `hypo=` 90 m below the last depth
  node, 90 m past the last x node or 60 m before the first y node, and
  the start errors of the other four of zero mean: that event is
  written as given with columns 5 and 6 at 0, the summary line counts
  4 of 5 relocated, and the other four are within 1 m of their planted
  hypocentres. They are found to 0.00 m; before the change all five
  were written relocated, the four 489 to 576 m off. With every event
  of `hypo=` on the grid, all five are relocated. With every event of
  `hypo=` below the last node, the run is refused in one line that
  counts them, and writes nothing; before the change it ran and wrote
  all five 1990 m deep, relocated. Four events within 150 m of the x
  face and a fifth whose picks put it 100 m past the face, read from
  the fields of a cube four nodes wider, from starts on the grid: the
  fifth is written on the face, x = 2000 m, relocated, and no event is
  off the grid; the same at the bottom, with a cube four nodes deeper.
  Before the change the fifth was written 378 m past the x face and
  369 m below the bottom, relocated. What the face cuts from the
  fifth's step is given back to the other four (#229, 2026-12-13):
  in both runs they are within 15 m of where they are, where they were
  88 to 94 m and 100 to 102 m off, and at the bottom the fifth, left
  fewer than `mindt=` rows of weight by them, leaves the system and is
  written as `hypo=` gives it, on the bottom, 4 of 5 relocated and
  none held. Four events whose picks put them 100 m past the x face and
  a fifth inside, `maxstep=20` (2026-12-13 23:03 MST): no event moves
  further than 20 m in one iteration, and in twelve the fifth is within
  25 m of where it is, not on the face; the shares once took it 30.0 m
  in one iteration and onto the face, 134 m off. One of five events on the x face itself, exact picks, its
  start 12 m inside: every event within 0.1 m of where it is, the
  centroid of the starts held within 0.1 m; before #229 the five were
  3.2 to 3.7 m off. The summary line of the run by the x face
  ends with the count of that event, one held on a face of
  the grid; that of the run with `below=1700` below counts its five;
  with `below=650` on L5's inputs, a limit inside the cluster, no
  event is written above 650 m and the line counts those written on
  it, relocated, as held on the ground limit, and none on a face, and
  the events 650 and 700 m deep are within 5 m of where they are,
  where they were 84 and 81 m off before #229 gave the cut back; and
  on L5's inputs alone it counts none held [control]. Before #229 the
  line counted none of them. An event left out is in no pair (#229):
  in the three runs with event 3 of `hypo=` off the grid the header
  and the summary line count the 6 pairs and the 96 differential times
  of the other four, where they counted 10 and 160, and with every
  event on the grid 10 and 160 [control]. With `maxngh=1`, the pairs
  found from a `pairhypo=` of the planted positions, and event 0 of
  `hypo=` below the last node: event 2, whose nearest neighbour event
  0 is, pairs with the next one and is relocated, the line counts 4 of
  5 relocated from 3 pairs and 48 differential times, and `pairsout=`
  holds no row of event 0; before #229 event 2 had no row of weight
  and was not relocated, 3 of 5 from 4 pairs and 64. With event 0 on
  the grid the four pairs of the nearest neighbours are found, two of
  them with event 0, and all five are relocated [control].
  `below=5000` and `below=1901`
  are each refused in one line, as in L23, and nothing is written;
  before the change every event was written 5000 m deep, and 1901 m
  deep with one at 6510 m. With `below=1700` and the `ground=` of L23
  whose surface is 500 m deeper over the cluster, every event is
  written on the last node, 1900 m deep.
- **L25, double through** (#195, 2026-12-04 17:52 MST): the three
  events of L3, their picks with 10 ms of noise, and L3's fields moved by 1 to 2 ns,
  each value one float32 cannot hold. `hypoloc` with double picks, a
  double `ttp=`, a double `tts=`, and double picks and fields, the
  others float: the locations and `residout=` are `native_double`,
  each pick's residual equals the fields read trilinearly in float64
  (sect. 4 item 1) at the location written, less its origin shift, to
  $10^{-12}$ of the times, and column 6 equals the median of their
  absolute values to a relative $10^{-12}$. A double `ground=` and a
  double `hypo=` of the same values, with float picks and fields,
  write `native_float`, the float run to the byte [control]. The five
  events of L5 moved off the nodes by up to 20 m, by amounts float32
  cannot hold, their picks read from the moved fields at those places
  in float64, and `hypo=` the places and origin shifts themselves, but
  event 3 given 90 m below the last node: `ddreloc` with double picks,
  `ttp=` and `hypo=` writes the relocations and `pairsout=` as
  `native_double`, each other event relocated and written where it is
  to a relative $10^{-12}$, its origin shift to $10^{-12}$ s, and event
  3 exactly as given; its double `pairsout=` given back as `pairs=`
  gives the same relocation to the byte. Double picks, `ttp=`,
  `hypo=` or `tts=` alone among float inputs write `native_double`. A
  double `ground=` and `pairhypo=`, or a double `pairs=`, of the
  values of the float run's, write `native_float`, the float run to
  the byte [control].
- **L26, a catalogue of several clusters** (#429, 2026-12-06 06:59
  MST, `test_ddreloc_clusters`): a cube of 31 nodes of 100 m at
  3000 m/s under one layer of air nodes, sixteen stations on the
  ground, and three clusters of twenty events 1100 m or more apart and
  700 m or more from every face, from starts about 40 m off on each
  axis, the picks read from the fields between the nodes with noise of
  5 ms on P and 10 ms on S. With `maxsep=600` and with `maxsep=` at
  its default the 383 pairs join no two clusters: every event is
  relocated and the summary line ends "3 clusters that no pair joins",
  where it said nothing before #429. With `maxngh=25` pairs join the
  three, and each cluster run alone is one: the line counts none
  [control]. A sixty-first event between two of the clusters, given
  rows to one event of each with `pairs=`: with three rows to each it
  has fewer than `mindt=8` and leaves the system, 60 of 61 are
  relocated and the line still counts three, the clusters being those
  of the rows in use; with eight to each it is in the system and joins
  the two, 61 of 61, and the line counts two. Each cluster has its own
  tie (2026-12-06 07:38 MST): with exact picks, with the noise and
  with twice the noise, each cluster of the catalogue is written with
  its centroid within 5 m of that of its starts (0.0 m; under the one
  tie 9 to 22 m, 63 to 191 m and 192 to 620 m), as each cluster run
  alone is [control]; every event is within 2 m of where the run of
  its cluster alone writes it (1.1 m at most); and by conjugate
  gradients (`densemax=4`) the centroids are held the same and every
  event is within 1 cm of the dense solution. Three more events given
  with `pairs=`, the first with five rows to each of the other two:
  those two have fewer than `mindt=8` rows and leave the system, and
  the first, with ten rows of weight and none in use, is a cluster of
  one. 61 of 63 are relocated and the line counts four clusters; the
  event is written where `hypo=` gives it, relocated, the other two as
  given, not relocated; and the sixty are within 1 m of where they are
  without the three (0.05 m; under the one tie up to 290 m, with 60 of
  63 relocated), dense and by conjugate gradients.

## 7. Out of scope, on purpose

The source's `sphere` start, its pykonal solver (GPL-3, never
crossing), the polynomial station corrections of its L14r model, the
cross-correlation differential times of the matched-filter
detections, and every figure and table of the Kilauea reports. Each
can follow as an option of these tools. (The bootstrap of the
arrivals has followed: sect. 4 item 9 and sect. 5 item 5.)

## 8. Decisions taken here, and what is flagged

- **D1, the frame.** Depth down on axis 1 and in the tables, where
  the source held elevation up; the tools negate at their edge, so
  the arithmetic is the source's. Coordinates in a local frame,
  because the tables are float32.
- **D2, scikit-fmm's stencil, kept.** Run as a black box, scikit-fmm
  keeps a second-order value found on one side of an axis when the
  other side's neighbour turns out earlier, pairing a first neighbour
  from one side with a second neighbour from the other. That is not
  the textbook stencil; it is what made the Kilauea fields, and the
  tool reproduces it to the bit. **Flagged**: keep it, or take the
  textbook stencil and let the fields differ from the published ones
  by a few milliseconds.
- **D3, a negative discriminant.** scikit-fmm's update there was not
  learned from the black box; the tool falls back to first order, and
  then to the earliest one-axis time, and stderr counts them. Where
  that happens the fields differ from the source's by milliseconds
  (L7 meets none that changes a stored node; a 25 m cube at `r0=6`
  had five, 1.2 ms at most; the Kilauea S fields of L8, 3 ms at most).
  **Flagged**: worth learning, if the fields are to be the published
  ones to the bit.
- **D4, a node without a time.** The source left air below the ground
  and unreached ground at NaN; the tool gives them the field's
  largest time, so no NaN reaches a location.
- **D5, no scipy.** The double difference's normal equations are
  formed with numpy (the source used a sparse product: the same
  equations, rounded in another order) and, above `densemax=`,
  solved by conjugate gradients where the source factorised them
  (sparse LU with a Woodbury update for the four rows).
- **D6, the tie of the mean is soft**, as in the source: on the
  example of `examples/earthquake_location` the centroid moves 34 m.
  **Flagged**: whether `wcon=`'s default should be larger. **Changed
  2026-11-30 12:43 MST** (#84): those 34 m were one event. The
  example's cube ended at 1200 m, and `ddreloc` moved an event from
  1178 m to 2051 m deep, 851 m below the last node, where the fields
  hold no time. With the cube at 1600 m no event of the example leaves
  the grid and the centroid moves 0.0005 m, so the example no longer
  shows the tie moving the mean. The flag is left for a case that
  does. **Changed 2026-12-06 06:59 MST** (#429): a case that does, and
  not by `wcon=`. The tie is one for the catalogue, and where the rows
  make several clusters that no pair joins, the mean of each moves
  under a mean of the catalogue held to 0.00 m: 62.9, 191.3 and
  138.5 m on L26's catalogue with noise of 5 and 10 ms, and 62.9,
  191.4 and 138.5 m with `wcon=10000`. The rows hold the sum they are
  given, and for such a catalogue it is the sum over clusters that
  nothing joins. The summary line counts them (sect. 5 item 3); the
  tie is as it was. **Changed 2026-12-06 07:38 MST** (#429): the tie
  is one for each connected cluster of the rows in use (sect. 5 item
  3), still a weighted row and of the same weight. On that catalogue
  each centroid is then written 0.0 m from that of its starts, with
  `wcon=` at its default as with `wcon=10000`. With one cluster the
  rows are those of the one tie, and the default of `wcon=` is as it
  was.
- **D7, the source's constants are defaults**, the scale-dependent
  ones included (`below=`, `maxstep=`, `maxsep=`, `h=`, `steptol=`,
  `r0=` in node spacings): they are the published workflow's.
  **Flagged**: `docs/specs/source-location-v1.md` D6 gave no default
  to scale-dependent values; these keep theirs.
  **Changed 2026-11-29 22:31 MST** (#81): ruled, they stay. `h=50` over
  `below=25` put the upper point of the vertical difference in the
  air for every event on the limit; the ruling is to use the
  published constants and to take the derivative from points in the
  ground there (D10), not to move a default.
- **D8, an event without a pick** is refused by `hypoloc`; the
  source let it through with a NaN misfit. **Changed 2026-11-30 12:44
  MST** (#87): so is an event with one, two or three picks, fewer than
  its four unknowns, in the same line, which names the event and its
  count. The source, and the tool until now, returned a location for
  it, marked converged with a residual of zero. **Flagged**, what a
  count cannot catch: four picks that do not fix four unknowns. P and
  S at two stations give two distances and leave a circle: on a 100 m
  cube with exact picks such an event is located 170 m from where it
  is, converged, the residual zero, before the change and after it.
  **Changed 2026-12-01 00:01 MST** (#117): ruled, that case is
  refused. An event whose picks come from fewer than three stations is
  refused in one line that names the event and the count of its
  stations; P at four stations and P and S at three are taken.
  **Flagged**, what a count of stations cannot catch either: three
  stations in a line. An event can turn about that line with every
  distance kept, so they leave a circle as two stations do. Measured
  on a 100 m cube with exact P and S at three stations 900 m apart on
  a line and the event 400 m to one side of it, 800 m deep: from a
  start on the event's side it ends within 2.5 m of the event, not
  marked converged with the defaults; from a start on the other side
  it is written 798 m from the event, at its image across the line,
  not marked converged after the 20 iterations of the default, and
  marked converged there with `maxiter=100` (in 88 iterations) or with
  `h=10` (in 8, 799 m from the event, the residual 0.02 ms); from a
  start on the line it ends under the line, 415 m off, not converged.
  The same picks at three stations in a triangle find the event to
  0.0 m. The test of the rank of an event's equations, which would see
  a circle of either kind, was offered with the issue and ruled not
  wanted now.
- **D9, the names** `ttfield`, `hypoloc`, `ddreloc`: `eikonal` is
  the surface-wave tool of #35, and `dd` is taken.
- **D10, the vertical derivative next to the surface** (#81,
  2026-11-29 22:43 MST). The source takes every derivative by a
  central difference of `h=`, and so did both tools. Within `h=` of
  the surface `hypoloc` now parts from the source on purpose, so L7's
  parity of the absolute locations is for events that stay deeper; its
  figures are of 2026-11-16, before the change. `ddreloc` keeps the
  central difference everywhere, (d) below. Three forms that read only
  points in the ground were measured on fields of `ttfield` at 100, 50
  and 25 m: the one-sided difference from the event's point,
  $(T(z + h) - T(z))/h$ in depth; the second-order one-sided
  difference, $(-3T(z) + 4T(z + h) - T(z + 2h))/(2h)$; and the central
  difference with its upper point pulled down to the surface. Against
  the closed form of a half space, 25 to 49 m under a flat surface at
  24 station and point pairs, the central difference is off by up to
  8.7 ms per 100 m and has the wrong sign at all 24 down to 35 m; the
  three are off by up to 1.9, 3.5 and 1.9, and the second-order one
  has the wrong sign at 2 of the 24 on the 25 m grid. Of 200 events
  150 to 1500 m deep, each started at the surface up to 150 m off in x
  and in y, the first and the third find every one within 1 m on each
  grid, with exact picks and with two picks of each event wrong by
  half a second, where the central difference leaves 164 to 189
  unconverged; the second-order one leaves up to 4. Under a plane
  dipping 10 and 25 degrees and under a hill and a ridge 250 m high
  with slopes to 40 degrees, on 50 and 25 m grids with exact picks,
  the first leaves 0, 0, 1, 0, 15 and 9 of 200 unconverged, the second
  2, 1, 6, 7, 32 and 25, the third 1, 1, 2, 4, 22 and 22. The first is
  taken: the simplest, the right sign everywhere, and the fewest
  events left behind. That an event which never comes within `h=` of
  the surface is located as before to the bit was checked by checksum
  on the outputs of L3, L4 and the example flow before and after, and
  on a run of the example with five of its thirty starts put on the
  surface, where those five rows alone differ. No test holds it: a
  tool's output is not promised to the bit across compilers and
  platforms (`docs/versioning.md` sect. 4).
  **Flagged**, what the change does not mend. (a) An event whose
  solution lies within `h=` of the surface is found less well than a
  deeper one, and there the third form does better on the finer
  grids: of 200 events 26 to 50 m deep with exact picks, 70 and 103
  are within 1 m on the 50 and 25 m grids, against 112 and 184.
  (b) Where `h=` is half the node spacing and the event is on a plane
  of nodes near the surface, the central difference straddles two
  cells whose vertical slopes differ by a factor of two to three, the
  iteration closes by about half at each step, and `steptol=` stops
  it early: an event 100 m deep on a 100 m grid is found to 1.2 m
  from a start 200 m deep, before and after the change, and to 1.9 m
  from the surface after it, where L3 asks 0.5 m. (c) Under steep
  ground the horizontal differences are central as before, and they
  and the time at the event itself can read air nodes of the columns
  beside it: of the 15 events the first form leaves unconverged under
  the hill on the 50 m grid, 8 have a horizontal difference point
  above the ground of its own column and 8 an air node in the cell of
  the event (none of the 9 on the 25 m grid). Of the 15 and the 9,
  12 and 8 are left unconverged with `h=10` too, whose vertical
  difference never leaves the ground. (d) `ddreloc` keeps the central
  difference everywhere: no fault of its own next to the surface was
  shown, and its behaviour for a start within `h=` of the surface was
  not examined beyond one trial. In that trial, the five events of L5
  with one start moved to the surface (the starts' mean depth 490 m,
  the truth's 620 m), the one-sided rule ended 159 to 216 m off and
  the central difference 51 to 67 m off. Items (a) and (b) are one
  matter, ruled a stated limit (#95): D13 has the ruling, the numbers
  by depth and grid, and what to set.
- **D11, the straight-ray start is a limit, and stays** (#82). The
  maintainer's ruling: "state it as a limit, with suggestions. The
  start is not changed." Sect. 3 item 3 gives every ground node
  within $r_0 + 2d$ the straight-ray time over the slowness of item
  2, whose air holds the ground's value, so near a station the field
  takes no account of the air, or of a sharp change of velocity,
  between the station and the node. Measured 2026-11-29 on cubes of
  50 m nodes. (1) Relief: a station on a floor 150 m from the foot of
  a wall 300 m high, in 3000 m/s, reads 0.1202 s at the lip of the
  wall, the time of the 360.6 m line across the air, where no path in
  the ground takes less than 0.1377 s and the path round the foot of
  the wall takes 0.1514 s; 288 of the 7380 nodes of the plateau are
  more than 2 ms earlier than any path in the ground. (2) A sharp
  change of velocity: with 500 m/s on the two shallowest node rows
  over 3000 m/s, the field of a surface station reads 1.2912 s at a
  point 1500 m deep and 3 km away, and the field of that point reads
  1.2611 s at the station, 30.1 ms apart on one path. The manual
  (`tools/ttfield/tool.toml`) says so and suggests, where relief or
  such a change lies within $r_0$ of a station: a smaller `r0=`
  (`r0=2` brings (2) to 2.7 ms; `r0=3` leaves no node of the plateau
  early in (1), and the lip at 0.1667 s, late by the coarse march's
  own error at a wall), or the two levels of `fine=` (in (1) the lip
  reads 0.1511 s with the default box and 0.1505 s with `boxup=40`,
  and the plateau is within 8.6 and 5.8 ms of the path round the
  foot; (2) becomes 1.7 ms). The box has its own straight-ray start,
  `r0f=` fine spacings. The default of `r0=` stays D7's.
- **D12, the edges of what `hypoloc` is given** (#84, #85, #87, #91).
  Four faults found by the audit of #79 lie where an event's problem
  ends: too few picks, the ground limit, the faces of the travel-time
  grid, columns with no ground. What was decided and measured for
  each, and what is left.

  **Too few picks** (#87, 2026-11-30 12:44 MST). The refusal is D8's,
  extended, and D8 flags what it leaves. Refusing was taken over
  writing the event as not converged: a location from fewer picks than
  unknowns has no meaning to carry, and an event without a pick was
  refused already.

  **Held at the ground** (#91, 2026-11-30 12:44 MST). Column 10 says
  where the solution written is, not what the run met on the way: a
  reader can check it from the row, the depth less the surface of the
  column being `below=`. "On the limit" is equality: an event put on
  the limit is given the limit's value, and one that converged below
  it by any amount carries 0.

  **The faces of the grid** (#84, 2026-11-30 12:45 MST). Two rules
  were built and measured on the audit's trial: a cube of 31 nodes of
  100 m, ten stations, 300 events within 150 m of the x face or of the
  bottom, starts up to 300 m off and inside the grid, noise of 10 ms
  on P and 20 ms on S. The measure is the location of the same picks
  in a cube six nodes larger on each axis, where no face is near:
  there 25 of the 300 solutions lie past where the face was, 71 within
  50 m inside it, and 204 further in, and the build of main and the
  change give the same 300 rows to the bit. In the small cube the
  build of main marks 297 converged, 25 of them off the grid, and 27
  of the converged are more than 5 m from the larger cube's solution,
  22 more than 25 m, 138.7 m at most. The direction's rule (central
  differences, and no event converged where a point of its differences
  is off the grid) marks 208 converged, none off the grid; 6 are more
  than 5 m from the larger cube's solution and 2 more than 25 m,
  102.0 m at most. Of the 71 events whose solution lies within 50 m of
  a face it marks 67 not converged, which are 1.6 m from the larger
  cube's solution in the median and 23.3 m at most, and the other 4
  converged 39.7 m from it in the median: held from converging in the
  band, where a central difference still reads the face for its outer
  point, the iteration wanders until a step ends outside the band. The
  one-sided difference of sect. 4 item 1 marks 281 converged, none off
  the grid; 2 are more than 5 m from the larger cube's solution and
  none more than 25 m, 19.3 m at most, which is what two events far
  from any face differ by between the two cubes (19.6 m with the build
  of main). All 71 converge, 0.11 m from the larger cube's solution in
  the median and 4.0 m at most. Of the 25 whose solution lies past the
  face, 6 converge on the face within 5.9 m of it and 19 are held
  there, not converged. With exact picks the build of main finds the
  92 events within 50 m of a face to 1.79 m at most, the direction's
  rule finds all 300 to 0.01 m and marks 93 not converged, and the
  one-sided difference finds all 300 to 0.00 m, converged. So the
  one-sided difference was taken: no event is marked converged away
  from its solution because of a face, and an event within `h=` of a
  face is located and said to be. A start above the grid's first depth
  node is not refused, where the direction refused every start off the
  grid: it is above the ground, the tool has always put such a start
  on the ground limit, and the fault of the issue does not arise
  there. That an event which never comes within `h=` of a face is
  located as before to the bit was checked by checksum of every value
  written, with the build of main at 83ce1a8 and with the change, on
  the inputs of L3, L4 and L9, of L7 with its five starts on the grid,
  and of `examples/earthquake_location` with its cube at 1600 m: no
  value differs but column 10 (#91). On the example as it was, with
  its cube ending at 1200 m, 25 rows of thirty differ. Three events
  had ended below the cube: the build of main wrote events 9 and 11 at
  1250 and 1261 m, marked converged, and one start of event 26 ended
  at 1742 m, which gave the 565 m of depth range that the example's
  page took for a systematic depth error. With the change event 9 is
  held on the face at 1200 m, not converged, where the cube at 1600 m
  puts it at 1233 m, and events 11 and 26 converge at 1165 and 1178 m,
  within 2 m of where that cube puts them. The other 22 rows differ
  because one of the example's three start depths, 1200 m, was the
  face itself, where the derivative with depth is now one-sided: every
  run from that start takes another path, 8 events move, by 1.1 m at
  most, and 6 keep another start. **Flagged**: `ddreloc` has neither
  rule. On that example, from the absolute locations of the build of
  main, it moves event 26 from 1178 m to 2051 m deep, 851 m below the
  last node, and writes it as relocated; with the cube at 1600 m no
  event of the example leaves the grid. It is left as it is here, for
  an issue of its own. **Changed 2026-12-03 15:07 MST** (#112):
  `ddreloc` has the rule of the step now, and a rule of its own for an
  event of `hypo=` off the grid (sect. 5 item 4); its differences stay
  central. D17 has what was decided and measured.

  **Columns with no ground** (#85, 2026-11-30 12:45 MST). A step that
  would end over such a column is halved and not refused: a refusal
  would stop a whole catalogue for where one iterate of one start
  went. In the cases tried the halving of sect. 4 item 3 for a misfit
  that grows already turns most such steps back, since the nodes of a
  column with no ground hold the field's largest time; L13's event is
  one it does not, its picks holding that time too, and was written
  with depth = inf. **Flagged**, what is not mended: next to a column
  with no ground the times are wrong before any step is. Its nodes
  hold the field's largest time (1.2 to 1.4 s in the trial below), so
  within one cell of the column the interpolated time is a blend of
  the two, and within `h=` more the differences read it. On a cube of
  31 nodes of 100 m with no ground at x of 500 m or less, ten stations
  and exact picks, of 150 events 10 to 250 m from those columns 17 are
  marked converged more than 100 m from where they are, 406.6 m at
  most, where all 150 events 700 m or more from them are found within
  0.01 m; with noise of 10 ms on P and 20 ms on S, 19 against 2. It is
  the start that decides (added 2026-11-30 22:59 MST): every one of the
  17 started on the first column with ground or within `h=` of it, as
  47 of the 150 did, 31 of them ending more than 1 m off; of the 103
  that started further away none ended more than 10 m off, and the 6
  over 1 m had the event itself within 50 m of that column. The
  numbers are the same before the change and after it: no step of that
  trial ended over a column with no ground. Neither rule of this item
  helps there; an event wants a model around it. `ddreloc` is not
  changed: with `air=nan` it writes every depth as inf, relocated,
  exit 0, and it is left for an issue of its own. **Changed 2026-11-30
  23:37 MST** (#113): it refuses that `air=` now, in `hypoloc`'s words
  (sect. 2). **Changed 2026-12-01 00:06 MST** (#116): ruled, the first
  step only. An event that starts or ends beside such a column is no
  longer marked converged (sect. 4 item 5), and no location changes.
  Measured on the trial above, before the change and after it. With
  exact picks and one start, 135 of the 150 events were marked
  converged: 17 more than 100 m off, 20 from 1 to 100 m off, 98 within
  1 m. All 17 are flagged now, and the 20, and 8 of the 98; the 90
  still marked converged are within 0.01 m. Sixty events are flagged
  in all, 15 of them not converged before either, and none of the 150
  control events. No value of the 300 rows differs but column 9, in 45
  rows, 1 to 0. With noise of 10 ms on P and 20 ms on S, 116 were
  marked converged and 25 of them are flagged, 15 of the 19 that were
  more than 100 m off among them; the 4 left are as far off as 2 of
  the 150 control events are, by the noise. With three starts (500 m,
  1500 m and the table's depths), every start of an event shares its x
  and y, so the 47 events that start beside the columns are flagged at
  every start, and 13 more end beside them from every start: those 60
  are written not converged, the start kept being the one of lowest
  misfit, which moved 6 rows by up to 31 m from what was written
  before. Eight events are flagged at some starts and not at others:
  each keeps a start that is not flagged and converged, within 0.0 m
  of the event, where its flagged starts ended 34 to 375 m off.
  **Flagged**, what the step leaves: the reading itself. Times are
  still interpolated across the nodes of such a column and differences
  still taken through them, so an event beside one is located as badly
  as before, and only said to be. The mending, a column with no ground
  treated as a face of the grid is since #84, is deferred with #112.
  **Noted 2026-12-03 15:07 MST** (#112): the change of #112 is about
  the faces of the grid alone. This mending is not part of it and is
  still to be done, in both tools. **Changed 2026-12-13 22:24 MST**
  (#229, ruled by the maintainer 2026-12-13): `ddreloc` takes the
  first step that #116 gave `hypoloc`. Its summary line counts the
  events relocated whose start or solution is beside such a column,
  and nothing else of them changes (sect. 2, sect. 5 item 4). The
  mending in both tools is #470. **Changed 2026-12-13 23:44 MST**
  (#470 and #469, decided on the maintainer's rules 2026-12-13): the
  mending, a column with no ground treated as a face of the grid is
  since #84, in both tools. Where a point of a difference along x or
  y would read a node of such a column the difference is one-sided
  from the other point (sect. 4 item 1, sect. 5 item 3); a step is cut
  along itself where the event's time would first read one, and an
  event on that face keeps the part of its step along it (sect. 4
  item 3, sect. 5 item 4, the cut given back in `ddreloc`); a start,
  or an event of `hypo=` in `ddreloc`, whose time reads one is put on
  the face (sect. 4 item 8). The rule of #85 above is replaced by the
  face, and a refusal or a halving is not needed for the reason given
  there: no step ends over such a column. The flag of #116 is left for
  what the face cannot mend: a start with no cell of four ground
  corners within two cells, and ground between two such columns
  narrower than a difference. On the case of #470 (the note at the
  top) both tools find the five events to 0.00 m, converged, where
  they were 9.1 to 18.3 m off. The trial of 150 events on the cube of
  31 nodes above was not made again.

  **Unchanged inside, to the bit** (2026-11-30 12:45 MST). With the
  four changes together, an event that has four picks or more, starts
  on the grid over ground, and never comes within `h=` of a face or
  over a column with no ground is located as before, bit for bit, and
  so is every value of its row but column 10: checked by checksum of
  every value written, with the build of main at 83ce1a8 and with the
  changes, on the inputs of L3, L4 and L9, of L7 (its five starts on
  the grid) and of `examples/earthquake_location` (its cube at
  1600 m), and on the 300 events of the larger cube above. Column 10
  differs in 17 rows, 1 to 0, the three of L9's start at the surface
  and the 14 of L7. `ddreloc` gives the same values to the bit on L5,
  and on L7 and the example from the same absolute locations. No test
  holds it: a tool's output is not promised to the bit across
  compilers and platforms (`docs/versioning.md` sect. 4).
- **D13, the accuracy near the ground surface with the defaults is a
  limit, and stays** (#95, 2026-11-30 12:47 MST). The maintainer's
  ruling: "yes a stated limit". Nothing in the method changes, and
  `h=50` and `steptol=5` stay the defaults (D7). The limit, with exact
  picks on flat ground under twelve stations: an event 100 m deep on a
  100 m grid is found 1.19 m off from a start 200 m deep, where one
  800 m deep is found to 0.00 m. The event is on a plane of nodes,
  `h=` is half the node spacing, and the central difference straddles
  two cells of the interpolant whose vertical slopes differ by a
  factor of two to three; each iteration closes about half of what is
  left (5.17, 2.44, 1.19 m), and `steptol=5` ends it at the fourth. By
  depth and grid, 200 events a class, each started at the ground
  surface up to 150 m off in x and in y, the count found within 1 m on
  grids of 100, 50 and 25 m: 200, 70 and 103 of the events 26 to 50 m
  deep, whose solution is itself within `h=` of the surface (D10's
  item (a)); 157, 195 and 199 of those 50 to 150 m deep; 200, 200 and
  200 of those 150 to 1500 m deep, which are all within 0.5 m as well,
  0.47 m at most. That last class is where L3's 0.5 m holds. What to
  set where events lie nearer the surface or the grid is coarser,
  measured 2026-11-30 on the same events: a smaller `h=`, a smaller
  `steptol=`, or both. For the event 100 m deep: 0.15 m with `h=25`
  and 0.08 m with `h=10`; 0.59 m with `steptol=1`, 0.29 m with
  `steptol=0.5` and 0.07 m with `steptol=0.1`, in five, six and eight
  iterations for four. For the classes, within 1 m on the three grids:
  with `h=10`, 200, 162 and 196 of the events 26 to 50 m deep and 196,
  197 and 200 of those 50 to 150 m deep; with `steptol=0.5`, 200, 177
  and 197 and 200, 200 and 200; with both, 200, 198 and 200 and 200,
  198 and 200. A smaller `steptol=` costs iterations, and of the
  events 26 to 50 m deep on the 50 m grid it leaves 4 not converged at
  `maxiter=` with `steptol=0.5` and 10 with `steptol=0.1`. A smaller
  `h=` has a cost of its own from a start at the ground surface: on
  the 50 m grid `h=10` left one of the 200 events 50 to 150 m deep
  90 m off, marked converged, and `h=25` and `h=10` each left one of
  the 200 events 150 to 1500 m deep 368 m off, not converged, where
  the default and a smaller `steptol=` alone left none; from starts in
  the ground a smaller `h=` left none either. The manual
  (`tools/hypoloc/tool.toml`) states the limit and these.
- **D14, the guards on what the two tools are given** (#113, #118,
  #119). Three kinds of input that neither tool checked: an `air=`
  that leaves no ground, fields that hold a value that is not finite,
  and an `h=` or a `below=` that is not a length. What was decided and
  measured, where a reader needs it.

  **Where the fields are checked** (#118, 2026-11-30 23:40 MST). Not
  as they are opened: where their times are read. After each
  evaluation of the times and their derivatives at the events'
  positions, the four arrays, one value a pick, are tested, and the
  first value that is not finite stops the run. A scan of the whole
  fields at open was measured and not taken. On the machine of the
  measurement (arm64, a solid-state disk), 207 fields of 55 by 128 by
  128 nodes, the size of the Kilauea fields of L8 stored every fourth
  node, are 0.75 GB: a scan for values that are not finite takes
  0.89 s when the file comes from the disk and 0.05 s from the cache.
  The same fields at every node are 47.7 GB, about a minute from the
  disk at that rate and more than the cache of most machines holds,
  and `tts=` doubles it, where a location reads only the cells its
  events pass through. The test where the times are read takes 2
  microseconds an iteration for 960 picks and 0.6 ms for a million. It
  finds only what an event reads: a nan elsewhere in a field is not
  found, and harms nothing. The interpolation runs with numpy's
  warning of an invalid value off, since an inf in a field makes one
  before the refusal can speak; nothing else is silenced.

  **Where the line for `h=` is** (#119, 2026-11-30 23:42 MST). At half
  the extent of the fields on their shortest axis. The differences of
  sect. 4 item 1 need, at each position, a point `h=` away that is on
  the grid, on one side at least. With `h=` up to half an axis every
  position has one. Past half, a band about the middle of the axis has
  none on either side, and past the whole axis no position has: there
  the tools read the face of the grid for the missing point and divide
  by `h=` all the same, which is a difference over a shorter base than
  `h=`, too small by that ratio. So the line is drawn where the rule
  of the spec stops being what is computed, and it needs nothing but
  the grid. Measured on a cube 3000 m a side (31 nodes of 100 m),
  twelve stations, 200 events 500 m or more from every face with exact
  picks, starts up to 150 m off on each axis, `hypoloc` before the
  change: `h=50`, 200 and 500 find every event within 0.00, 0.02 and
  0.17 m; `h=1000` within 2.73 m; `h=1400` and `h=1500`, the last
  taken now, leave 3 and 4 not converged, the largest error 140 and
  149 m; `h=2000` and `h=3000` leave 14 not converged, 185 and 120 m
  at most; `h=5000` leaves 24, 55 m at most, in ten iterations for
  four; `h=1e5` converges 2 of the 200, `h=1e6` to `h=1e10` none;
  `h=1e30` and `h=inf` mark all 200 converged where they started,
  141 m off in the median, the damping of sect. 4 item 3 having
  swamped a derivative that small. With noise of 10 ms on P and 20 ms
  on S the count converged goes 200, 199, 190, 165, 141 for `h=50`,
  1000, 1500, 3000, 5000. `ddreloc`, whose differences are central
  everywhere, located a cluster of five events to 0.01 m with `h=1500`
  and wrote it 146 to 345 m off with `h=5000`, all five relocated. So
  the line is not where the results turn bad, which is well below it
  and depends on how far the stations are: it is where `h=` stops
  meaning a step. The default is 50 m (D7). **Flagged**, seen and not
  mended: a finite `below=` deeper than the fields is taken. With
  `below=5000` on that cube the ground limit is 2100 m under the last
  node, both tools put every event of a cluster of five on it, off the
  grid, 4100 to 4260 m from where it is, `ddreloc` marking all five
  relocated and `hypoloc` three converged; in `hypoloc` the rule of
  #84 holds an event to the grid before the ground limit is applied,
  not after. **Changed 2026-12-03 14:45 MST** (#122): mended in
  `hypoloc`, whose limit is now held to the last node of the fields
  (sect. 4 item 3, D16); `ddreloc` is changed with #112. **Changed
  2026-12-03 15:07 MST** (#112): and in `ddreloc`, which reads the
  same limit and cuts a step at a face (sect. 5 item 4, D17): the five
  events are written on the last node, 2900 m deep, relocated.
  **Ruled 2026-12-03 15:31 MST** (D16): that `below=5000`, deeper than
  the fields under every column, is refused by both tools.

  **Unchanged on valid input, to the bit** (2026-11-30 23:42 MST).
  After each of the three changes, with the build of the branch before
  them and with the change: the 35 runs of `hypoloc` and `ddreloc`
  that the reference suite made before these changes (12 write an
  output, 23 are refusals) give the same checksum of every value
  written and the same refusal; so do L7's inputs with five starts
  through both tools, the 300 events of D12's trial in both cubes, and
  `examples/earthquake_location` run by its flow. What changes is
  input that ran before and should not have: for both tools
  `below=nan` and `below=-inf`, which meant no limit, and an `h=` of
  more than half an axis of the fields; for `ddreloc` also an `air=`
  that leaves no ground, an event of `hypo=` over a column with no
  ground, `vpvs=inf`, and fields with a nan, which it used to pass
  over.
- **D15, a drawn pick is that many copies, in the robust weights
  too** (2026-11-30 22:33 MST, draft #109's D12; kept by the
  maintainer's ruling of 2026-12-03 11:00 MST). The source (`loc_lib.locate_abs` with
  `mult`) sets a pick not drawn to NaN before the per-event median
  of the reweighting; numpy's median of a group with a NaN is NaN, the
  deviation becomes infinite and the biweight gives every pick of
  that event weight 1. Almost every event of a replicate has a pick
  not drawn, so the source's replicates are least squares without the
  reweighting of the full-data run, a different estimator from the
  one whose spread they are meant to measure; where it does reweight
  (the double difference, whose median is global) it reads the
  residual scaled by the root of the count, once. Here a pick drawn
  $m$ times is $m$ copies throughout: the weight of the source, and
  the median and deviation of each copy's residual over its
  uncertainty, counted $m$ times (sect. 4 item 9, sect. 5 item 5), the
  full-data estimator on the replicate; L21 checks it against the
  copies written out. The counts, the weights and the start choice
  are the source's. Without `boot=` nothing changes.

- **D16, the ground limit and the last node of the fields** (#122,
  2026-12-03 14:45 MST). The fault was the order of two rules and a
  limit that took no account of the grid: an event was held to the
  grid of the fields (#84) and then put on the ground limit, wherever
  that was. Two mendings were at hand: to refuse a `below=` deeper
  than the fields in one line, as one that is not finite is refused
  (#119), or to hold the limit to the grid. The second was taken
  first, and the first beside it by the ruling at the end of this
  item, for a `below=` too deep under every column. The
  limit of a column is the ground surface less `below=`, or the last
  node of the fields where that would be deeper, and every use of the
  limit reads that one value: the start, the step shortened at the
  limit, the event put on it after a step, and column 10. The order of
  the rules then no longer matters, and a limit on the grid is the
  number it was. The reasons for holding: the maintainer's steer for
  these fixes ("a flag is fine, don't narrow or over-reject"), and the
  limit is a column's own, so under ground with relief one value can
  be too deep for some columns and right for the rest. What a reader
  sees in a column where `below=` is deeper than the fields: the event
  on the last node, column 10 = 1, not marked converged, since an
  event that the limit holds keeps a full step that stays long.

  Measured 2026-12-03 on the issue's case, a cube of 31 nodes of 100 m
  whose last node is 2900 m deep, twelve stations and five events 740
  to 900 m deep with exact picks. With `below=5000` and with
  `below=3000` the build of main at 2c2a6cf2 writes every event 5000 m
  and 3000 m deep, three of the five marked converged; with the limit
  held to the grid and no refusal both wrote every event 2900 m deep,
  none marked converged, and by the ruling below both are refused. With
  relief, on the cube of `examples/earthquake_location`, whose last
  node is 1600 m deep and whose ground is 50 to 300 m above depth 0
  over its thirty events, `below=1700` puts the limit under the last
  node in three of the thirty columns. The build of main writes those
  three events 1650 m deep, one of them marked converged, after a
  warning of numpy; with the change they are 1600 m deep, none marked
  converged, and the other 27 rows hold the same values.

  **Unchanged on valid input, to the byte** (2026-12-03). Compared by
  sha256, header and binary, with the tree of main at 2c2a6cf2 and
  with the change: every file written by the 59 runs of the two tools
  in the location group of the reference suite as it was (15 write an
  output, 44 are refusals, in the same words), by the examples of the
  two manuals, by the six command lines of the functions test and by
  `examples/earthquake_location` run by its flow; and, on a cube of 31
  nodes of 100 m with sixteen stations, by `hypoloc` on 200 events
  500 m or more from every face (exact picks, noise of 10 ms on P and
  20 ms on S, and 60 of them from four starts), on 300 events within
  150 m of the x face or of the bottom (exact picks, the noise, and
  the noise with `below=200`), and on twenty events with `below=2800`
  and with `below=2900`, the last node itself. No file differs. The
  one refusal that follows a warning of numpy (L16) prints the line
  number of the warning in its file, which moved; its words are the
  same. No test holds it: a tool's output is not promised to the bit
  across compilers and platforms (`docs/versioning.md` sect. 4).

  **Ruled 2026-12-03 15:31 MST, the maintainer: refused.** A `below=`
  deeper than the fields under every column of `ground=` is refused
  by both tools in one line that gives the depth the fields reach
  under the ground, measured from the highest ground node of
  `ground=` to the last node of `ttp=`; a `below=` equal to that depth
  is taken, the limit being the last node itself. Such a run can
  place no event, and it said so only by `hypoloc`'s count of
  converged events: `ddreloc`, which has no such mark, wrote the five
  events of the issue's case on the last node, 2003 to 2163 m from
  where they are, and printed that all five were relocated. This is
  input that could never work, which the steer above leaves to be
  refused. Under some columns only the value is taken and the limit
  there is the last node, as measured above on the cube with relief.
  The byte comparison was run again after the ruling (the next
  paragraph): no run of it gives a `below=` deeper than its fields.
- **D17, `ddreloc` and the grid of the fields** (#112, 2026-12-03
  15:07 MST). What carried an event off the grid was the tie of the
  mean. From `h=` past a face an event has no derivative along that
  axis: the interpolant reads the face (sect. 3 item 2), so both
  points of a difference read one value. Its change there costs the
  rows nothing, and the four rows of sect. 5 item 3 give it whatever
  makes the sum of the changes zero. An event that `hypo=` gave off
  the grid, or that one step took past a face, was carried on from
  there: 851 m below the last node in the issue's flow, and to 6928 m
  deep, with `below=2800`, on a cube that ends 2900 m deep. Errors
  here are of positions about the cluster's centroid unless said
  otherwise, the measure of the example's check: the double difference
  keeps the centroid of its starts.

  **The step.** The rule of `hypoloc` is taken as it is (sect. 4 item
  3): a step shortened along itself to the face, an event on a face
  keeping the part of its step along it, the origin shift scaled with
  the position, as `ddreloc` did at the ground limit already. The
  other form at hand, to cut only the part of a step that crosses the
  face, was measured 2026-12-03 and is no better. On a cube of 31
  nodes of 100 m with sixteen stations, twenty events within 150 m of
  the x face from starts about 40 m off on each axis: with exact picks
  the rule taken leaves the events 1.02 m off in the median and 2.13 m
  at most, the other form 1.29 and 2.54 m; with noise of 5 ms on P and
  10 ms on S, 14.8 and 32.4 m against 14.8 and 32.2 m, where the same
  picks in a cube six nodes larger give 14.8 and 32.3 m. The build of
  main wrote one of the twenty 145 m past the face with exact picks,
  and 106 m past it with the noise. On five events with one on the x
  face itself the other form does better, (c) below.

  **The differences stay central** (sect. 5 item 3). On a face the
  outer point of a central difference reads the face, so the
  derivative across the face is half of what it is inside, and short
  of whole within `h=` of it. The one-sided difference that `hypoloc`
  takes there (#84) was tried in `ddreloc` on the same trials and
  gains nothing: 0.38 and 0.70 m against 0.38 and 0.69 m for twenty
  events within 150 m of the bottom, 1.04 and 3.69 m against 1.02 and
  2.13 m by the x face, and within 0.2 m of the central difference
  with the noise. An event held to the grid has a derivative of the
  right sign on every axis, and that is what the fault lacked.

  **An event that `hypo=` gives off the grid.** Three ways were at
  hand: to refuse it, as `hypoloc` refuses a start there (sect. 4 item
  8); to put it on the nearest face and relocate it from there; or to
  leave it out and say so. The third is taken, by the maintainer's
  steer for these fixes ("a flag is fine, don't narrow or
  over-reject"). A catalogue is not stopped for one event, and the
  flag is in the output already: column 5 at 0 and the position as
  given, which is what an event with too few rows gets. Its rows have
  no weight from the first iteration, so it is not counted among the
  rows of another event, takes no part in the median and the deviation
  of the reweighting, and reads no time that the others depend on. The
  second way is not taken for what a held event does to its neighbours,
  (b) below. Measured: with one event of `hypo=` 90 m below the last
  node, 90 m past the x face or 60 m before the first y node, the five
  events of L5 were all written relocated, the other four 489 to 576 m
  from where they are in space; now they are found to 0.00 m (L24). On
  the cube of 31 nodes, twenty events within 150 m of the bottom with
  the noise, three of them given 10, 35 and 60 m below the last node:
  the build of main relocates all twenty, writes twelve of them off
  the grid, as deep as 3128 m, and leaves the median error at 84.3 m;
  with the change the three are left out and the seventeen are 16.3 m
  off in the median and 29.9 m at most, where all twenty from starts
  on the grid are 16.6 and 42.3 m off. By the x face, with three given
  10, 35 and 60 m past it: fourteen written off the grid and 61.8 m
  before the change, 14.2 and 25.0 m after it. In the issue's flow,
  events 9 and 11 of `hypo=` are 50 and 61 m below the cube. They were
  relocated, to 1032 and 1028 m deep, and are now written as given;
  event 26 is held on the last node; the median error of the relocated
  events goes from 56.1 m to 60.0 m and the largest from 841 m to
  96.6 m, and their centroid moves 11.6 m from that of the absolute
  locations where it moved 34.4 m. The summary line counts the events
  relocated, "28 of 30 events relocated", and no more. The routine
  returns which events were off the grid, for the tool to count.

  **Flagged**, what the change leaves. (a) An event held on a face is
  written there as relocated, and nothing in the output says it was
  held; `hypoloc` says so by not marking the event converged. (b) Its
  neighbours are placed by it. The differences fix the shape of a
  cluster, so when one event cannot go where its picks put it, the
  others are written about as far back. Five events by the x face of
  L3's cube, one of them 100 m past the face by its picks (L24): it is
  written on the face, and the other four 88 to 94 m from where they
  are in space, 2 to 16 m about the centroid; at the bottom, 100 to
  102 m, and 1 to 3 m about the centroid. The build of main wrote the
  four as far off in space, 88 to 95 m and 101 to 103 m, and 71 to
  77 m about the centroid, with the fifth 378 m past the x face and
  369 m below the bottom; in a cube four nodes larger the five are
  0.3 to 5.3 m off about the centroid. (c) A step that is cut is no
  longer the step that the tie balanced, so the centroid of a cluster
  moves by its share of what was cut, and the double difference does
  not bring it back. With exact picks and one event of five on the x
  face itself, started 12 m inside it, the five end 3.2 to 3.7 m from
  where they are in space, and are there still with `niter=60`; the
  form that cuts only the crossing part leaves them 1.0 to 1.1 m off,
  and the build of main found them to 0.05 m, with that event written
  0.05 m past the face. (d) Columns with no ground are as they were in
  `ddreloc`: it does not keep an event off one, an event of `hypo=`
  over one ends in the refusal of #113 after a warning of numpy, and
  times are interpolated across them (D12). The notes of #113 and #116
  left a check of `hypo=` there and that mending with #112; neither is
  part of this change. **Changed 2026-12-05 22:42 MST** (#229), of
  (a): the summary line counts the events held, those relocated onto a
  face of the grid and those relocated onto the ground limit, apart
  (sect. 2, sect. 5 item 4). Held is said from the solution written,
  to the rounding of the float table, as column 10 of `hypoloc` is
  (D12): an event on a face that its picks put there is counted with
  one that they put further, and the row cannot tell the two apart
  either. The table keeps its six columns. A seventh would change the
  shape that every reader of the table depends on, and a third value
  of column 5 would change what "relocated" reads as (the check of
  `examples/earthquake_location` sums that column); a header key could
  carry the two counts, and is left for the maintainer to ask for.
  **Changed 2026-12-05 22:47 MST** (#229), of (d): an event that
  `hypo=` gives over a column with no ground is left out as one off
  the grid is, and counted (sect. 5 item 4), where it stopped the run
  at the guard of #113. The three ways of an event off the grid were
  at hand again, and the reasons are the same: `hypoloc` refuses such
  a start, the notes of #113 and #116 asked for a check like it, and
  the steer takes the flag over the refusal, so that one event does
  not stop a catalogue. The rest of (d) stands: `ddreloc` does not
  keep an event off such a column on the way, and times are
  interpolated across them (#469 and #470 since 2026-12-13, when the
  events relocated beside such a column began to be counted, D12).
  **Changed 2026-12-13 23:44 MST** (#469, #470): both are mended. Such
  a column is a face of the grid in `ddreloc` as in `hypoloc`: no step
  takes an event over one, and what its face cuts from a step, or the
  move of an event of `hypo=` put on it, is given back to the cluster
  as at the faces (sect. 5 item 4, D12).
  **Changed 2026-12-05 22:54 MST** (#229),
  the pairs: an event left out is in no pair that sect. 5 item 1
  finds, so that it takes no neighbour's place and is not counted. The
  trials of this item on the cube of 31 nodes were made again, with
  the tree of main at 2aae0498 and with the three changes of #229: 32
  runs, 9 of `hypoloc` and 23 of `ddreloc`, four of them new (the
  cluster past the bottom with two interior clusters in one catalogue,
  in both cubes, and twenty events 25 to 175 m deep, with exact picks
  and with the noise). Thirty give the same bytes, three of them
  refusals in the same words. The two that move are those with three
  events of `hypo=` just off the grid and near the others (the note at
  the top has the numbers); the run with three of `hypo=` more than
  `maxsep=` from every other event, which no pair held, does not move.
  **Changed 2026-12-06 06:59 MST** (#429), of the centroid: "the
  double difference keeps the centroid of its starts" is true of a
  catalogue whose rows join its events into one cluster, and of a
  catalogue of several only for all its events together (sect. 5 item
  3). The sixty events in three clusters of the trials below were
  compared byte for byte between two builds that carry the same tie,
  and not with where the events are: issue #429 made that catalogue
  again from its seeds and found the three centroids written 255.9,
  55.1 and 261.0 m from those of their starts, and 0.0 m with each
  cluster run alone. The summary line now counts the clusters of such
  a catalogue (L26). **Changed 2026-12-06 07:38 MST** (#429): each
  cluster has its own tie, so the sentence is true of each cluster of
  a catalogue (sect. 5 item 3). The runs of the trials below that hold
  three clusters in one catalogue are then no longer written as they
  were; they were not made again.
  **Changed 2026-12-13 21:37 MST** (#229), of (b) and (c), ruled by the
  maintainer on 2026-12-06: "give the cut part of the step back to
  that event's own cluster", for the release after the first, where
  the count in the summary line stood. Three ways were put to the
  maintainer for (b): to leave it with that count; to take an event that ends on a
  face out of the system, write it as given and run the others again;
  or to give what the faces and the ground limit cut from a step back,
  in equal shares, to the events of the held event's own cluster whose
  step was not cut, so that the tie holds on the steps taken. For (c)
  the forms of the cut were put again (along the step, the crossing
  part alone, the one-sided difference), with the rule of (b) beside
  the first, and the fault shown to be the tie and not the form. The
  third way of (b) with the cut along the step was ruled for both, and
  is sect. 5 item 4. The shares stay within the cluster: given to
  every event of the system, they moved two clusters that share no
  pair with the held one by 11.1 and 11.4 m, on a prototype measured
  on 2026-12-05. Its cost: an event held keeps its place on the face,
  so the shape about it is not mended (twenty events within 150 m of
  the x face, exact picks: 1.0 m in the median and 2.1 m at most about
  the centroid before, 1.4 and 7.0 m on the prototype), and the bottom
  case of L24 is 4 of 5 relocated. Measured 2026-12-13 on L3's cube,
  the cases of L24, the build of main at 58f7aee3 against the change:
  with one of five events 100 m past the x face by its picks the other
  four are 3.8 to 6.7 m from where they are in space, where they were
  88.0 to 94.2 m; at the bottom 9.3 to 9.8 m, where they were 100.3 to
  102.1 m, and the fifth, its rows' residuals against the four now
  large enough that the biweight leaves it fewer than `mindt=` rows of
  weight, leaves the system and is written as `hypo=` gives it, its
  start held to the grid, on the face. With one of five on the x face
  itself, started 12 m inside, the five are found to 0.00 m with the
  centroid of the starts, where they were 3.25 to 3.68 m off with the
  centroid 3.50 m away, at `niter=12` and at `niter=60`. With
  `below=650` inside L5's cluster the events 650 and 700 m deep are
  written 650.0 and 697.7 m deep, where they were 734.1 and 780.7 m,
  and the three shallower are on the limit, four being counted held
  with the one 650 m deep. The share is added once, after
  the two rules, and is not itself held by them: an event that it
  takes past a face or above the limit is put there after the step, as
  any event is, and what that moves is not given back. Holding the
  shares by the two rules again, and giving back what they cut until
  no step is cut, was tried: it holds the tie to the rounding, and with
  `below=650` it kept the event 700 m deep at its start, 685.5 m deep
  and 14.6 m off. Three of those five events lie above the limit, so
  the cluster written as near as the limit allows has its mean 660.0 m
  deep, deeper than the 657.1 m of its starts once they are put on the
  limit: a tie held exactly keeps the mean of the starts, and the
  share given once lets the mean follow the events that the limit
  holds after the step. That is the form measured for the ruling, and
  it is the one taken. Unchanged to the byte, compared as below with the tree of
  main at 58f7aee3: the files of the 174 runs of the three tools in
  the location group of the reference suite, 81 of them of `ddreloc`,
  of the examples of its manual, of the command lines of the location
  stream of the functions test, of `examples/earthquake_location` run
  by its flow, and of the tools' side of L7, but the three runs of L24
  named in the note at the top. The run of L24 with `below=1700` under
  relief, every step of whose cluster is cut, gets nothing back and is
  the same to the byte. **Changed 2026-12-13 23:03 MST** (#229): the
  shares were added after the cap of `maxstep=` and nothing held them,
  so a step could be longer than `maxstep=` allows and point against
  the event's own step: with four events held on the x face and one
  inside, under `maxstep=20`, the one inside took the four cuts, moved
  30.0 m in one iteration, and in twelve was driven onto the face,
  134 m off (a review of the branch, 2026-12-13). Two rules hold a
  share now. The share of an event whose step it opposes, the dot
  product of the two negative, is shortened until that step stops
  along its own direction, so that its step keeps a direction within a
  right angle of its own. Each event's share is shortened alone: to
  shorten every share of the cluster alike, to keep them equal, would
  let one event with a short step, as near the end of a run, hold back
  the shares of all, and the tie with them. Then the step and its share
  are held to `maxstep=`, shortened along themselves, as the step of
  sect. 5 item 4 is, the origin shift with them. The cap, which comes
  first in item 4, breaks the tie already where it binds, since it
  shortens some steps of a cluster and not others; what it and the two
  rules of the share take is not given back, so the tie holds on the
  steps taken where neither binds, and only there. That case now moves
  19.5 m in one iteration and ends 18.3 m from where it is in twelve,
  and 24.8 m at the default `maxstep=500`, as before. On the cases of
  L24 the share is shortened in some iterations: the four by the x
  face are 3.4 to 6.2 m from where they are, where the rule gave 3.8
  to 6.7 m, and those by the bottom 11.9 to 12.1 m, where it gave 9.3
  to 9.8 m; the event on the face itself is written at the same
  places, its origin shifts within $1.5 \times 10^{-12}$ s, and the run
  with `below=650` is the same to the byte. Compared with the branch before this
  change, every run of the location group of the reference suite in
  which no step is cut writes the same bytes. **Changed 2026-12-13
  23:57 MST** (#229, decided on the maintainer's rules 2026-12-13): the
  share is found for every cluster at once, where a loop over the
  clusters took each in turn and tested every event for each; the
  sums of the clusters with as many cut events are taken together, so
  that each is summed as numpy summed it alone. Nothing else changes:
  on 300 random sets of steps, cuts and clusters the two write the
  same bytes, and so do the 182 runs of the location group of the
  reference suite, the examples of the two manuals and
  `examples/earthquake_location`. One call with 16000 clusters of four events, a
  third of them cut, took 5.5 to 6.0 s and takes 0.006 to 0.03 s, on
  the Mac shared with some ten other runs.

  **Unchanged on valid input, to the byte** (2026-12-03). Compared as
  in D16, with the tree of main at 2c2a6cf2 and with the two changes:
  every file written by the 59 runs of the two tools in the location
  group of the reference suite as it was, by the examples of the two
  manuals, by the six command lines of the functions test and by
  `examples/earthquake_location` run by its flow. No file differs. On
  the cube of 31 nodes of 100 m, `hypoloc`'s runs of D16 again, and
  eleven runs of `ddreloc` in which the build of main moved no event
  off the grid: sixty events in three clusters more than 500 m from
  every face (exact picks, the noise, and twenty iterations with
  `mindt=4`); twenty within 150 m of the bottom (exact picks and the
  noise); twenty on the bottom and within 20 m of it (ten iterations
  and thirty); three runs in the larger cube; and the sixty with three
  of `hypo=` given 30 to 60 m off the grid and more than `maxsep=`
  from every other event, which no pair held, before the change or
  after it. Every one writes the same bytes. The nine runs that differ
  are those in which the build of main wrote an event off the grid as
  relocated or as converged: the two by the x face, the three with a
  `below=` near or past the last node, the events past the bottom by
  their picks, those with events of `hypo=` just off the grid, and the
  one with every event of `hypo=` there. So what moves is
  a run in which a step would have crossed a face, the ground limit
  was under the last node, or `hypo=` held an event off the grid, and
  no other. No test holds it: a tool's output is not promised to the
  bit across compilers and platforms (`docs/versioning.md` sect. 4).

## 9. Provenance

    Provenance: original work.
    Algorithm:  after Girard (2026), Kilauea_ambient REV3 r3_reloc
                tt_lib.py, make_tt.py and loc_lib.py and the MTUQ
                script reloc_multistart.py, a maintainer's program;
                with the papers below

each tool's files naming the parts they carry. The programs are the
maintainer's own (`docs/design/cwp-cteam-audit.md`, the r3_reloc
section), python, no Madagascar API, no licence text; they were read
in full.

## 10. Papers

- Beaton, A. E. and Tukey, J. W. (1974). The fitting of power series,
  meaning polynomials, illustrated on band-spectroscopic data.
  Technometrics 16(2), 147-185.
- Geiger, L. (1912). Probability method for the determination of
  earthquake epicenters from the arrival time only. Bulletin of Saint
  Louis University 8, 60-71.
- Rawlinson, N. and Sambridge, M. (2004). Wave front evolution in
  strongly heterogeneous layered media using the fast marching
  method. GJI 156, 631-647.
- Sethian, J. A. (1996). A fast marching level set method for
  monotonically advancing fronts. PNAS 93(4), 1591-1595.
- Sethian, J. A. (1999). Level Set Methods and Fast Marching Methods,
  second edition. Cambridge University Press.
- Waldhauser, F. and Ellsworth, W. L. (2000). A double-difference
  earthquake location algorithm: method and application to the
  northern Hayward fault, California. BSSA 90(6), 1353-1368.

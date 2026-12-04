# Earthquakes located in a 3D model with topography

Updated 2026-12-03 18:07 MST

We locate a cluster of thirty earthquakes under a hill: the
first-arrival travel times from every station to every node of a 3D
velocity cube, absolute locations from several start depths, and the
double difference. The events are planted, so every location can be
held to the truth. This is the chain of
`docs/specs/earthquake-location-v1.md`, at the size of a test.

## Run it

From this directory, with `gb` and the tools on `PATH` (the
[index](../README.md) says how from a source checkout):

```sh
gb plan --tree      # what would run, and why
gb run              # make every output
python3 check.py    # hold the outputs to the claims below
gb repro            # rerun apart and compare every output bit for bit
```

Every number the example depends on is in the `CFG` dictionary at the
top of `flow.py`; `check.py` reads its known answers from there too.

## The flow

A python action writes the P velocity on a 50 m grid, depth on axis
1, x on axis 2 and y on axis 3: 2200 m/s at the ground surface,
growing 0.8 m/s per metre below it, under a hill 300 m high at the
centre and ridges across the grid, with the air above the ground at
zero. The cube reaches 1600 m deep, so that every start and every
location lies inside it: the fields hold no time below their last
node. `math` divides it by 1.75 for the S velocity. Two more actions
scatter sixteen stations over the surface and plant thirty events in a
cluster 700 m deep, each with an origin shift.

`ttfield` solves the first-arrival time from each station to every
node, P and S, through the ground alone: straight rays near the
station, then fast marching, the air above the ground filled so that
the field interpolates up to the surface. A python action reads the
picks from those fields at the true positions and adds the origin
shift, a delay per station and phase, noise of 5 ms on P and 10 ms on
S, and 5 per cent of picks late by 0.2 to 0.5 s. The station delays,
60 ms on P and 100 ms on S, stand for the part of a real model's error
that every event of a cluster shares: the fields do not hold them.

`hypoloc` locates every event from the catalogue's rough positions,
the truth scattered by 150 m, and from 200, 700 and 1200 m deep, and
keeps for each the converged start of lowest median absolute
residual. `ddreloc` pairs each event with its neighbours, takes the
differences of their shared picks, and moves the events together. The
plain tasks name their fields through parameters (`ttp=`, `tts=`,
`ground=`, `hypo=`) and list them among their inputs, so the engine
knows to rebuild a location when a field changes.

`gb plan --tree` on a fresh copy:

```
vp                            run  this task has not run before
|-- vs                        run  upstream vp will rebuild
|   `-- tts                   run  upstream vs and stations will rebuild
|       |-- picks             run  upstream ttp, tts and truth will rebuild
|       |   |-- hypoloc       run  upstream picks, ttp, tts, vp and catalogue will rebuild
|       |   |   |-- ddreloc   run  upstream picks, ttp, tts, vp and hypoloc will rebuild
|       |   |   |   `-- draw  run  upstream truth, hypoloc, ddreloc and stations will rebuild
|       |   |   `-- draw      ...  shown above
|       |   `-- ddreloc       ...  shown above
|       |-- hypoloc           ...  shown above
|       `-- ddreloc           ...  shown above
|-- ttp                       run  upstream vp and stations will rebuild
|   |-- picks                 ...  shown above
|   |-- hypoloc               ...  shown above
|   `-- ddreloc               ...  shown above
|-- hypoloc                   ...  shown above
`-- ddreloc                   ...  shown above
stations                      run  this task has not run before
|-- ttp                       ...  shown above
|-- tts                       ...  shown above
`-- draw                      ...  shown above
truth                         run  this task has not run before
|-- picks                     ...  shown above
|-- catalogue                 run  upstream truth will rebuild
|   `-- hypoloc               ...  shown above
`-- draw                      ...  shown above
11 of 11 task(s) would run
```

## What check.py asserts

```
ok   every event converges: 30 of 30
ok   the starts agree on the depth for most events: median spread 0.40 m, at most 10
ok   every event is relocated: 30 of 30
ok   the double difference sharpens the cluster: median error about the centroid 60.8 m against 83.4 m, at most 0.75 of it
ok   the centroid stays near the absolute one: moved 0.0 m, at most 50
```

- **Every event converges** from its kept start, and **the starts
  agree on the depth** for most events: the median spread of depth
  over the starts that fit within 2 ms of the best is under 10 m (it
  is 0.40 m, and 2.8 m at most: here the starts agree for every event.
  Where two starts of an event end in minima far apart, that spread is
  the systematic depth error the several starts are there to expose).
- **Every event is relocated** by the double difference.
- **The double difference sharpens the cluster.** The station delays
  move every absolute location, by about 220 m, and mostly together;
  measured about the cluster's centroid, the double difference brings
  the median error from 83 m to 61 m, and the claim is at most three
  quarters of it.
- **The centroid stays near the absolute one**: four weighted rows tie
  the mean change to zero, softly; it moves less than a millimetre,
  and the claim is under 50 m.

The delays the double difference cannot remove are those that differ
between events of the cluster, and the pick noise: the differences of
two catalogue picks are as noisy as the picks.

## The figure

The flow writes [locations.png](locations.png): map view and an
x-depth section of the truth (open circles), the absolute locations
(blue) and the double-difference locations (red), the stations as
triangles.

<!-- figure: locations.png -->

The figure is not kept in the repository: `gb run` draws it beside
this page, and the project site shows the one drawn from the commit
the site was built from.

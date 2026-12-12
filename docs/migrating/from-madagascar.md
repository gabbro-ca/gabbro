# Coming from Madagascar

Updated 2026-12-11 12:03 MST

This guide is for a reader who works with Madagascar and wants to do
the same work here. It covers four things: how a program name there
becomes a tool name here, how a project's processing becomes a flow
file, what happens to the data files, and what deliberately does not
exist here. It describes this project only. Where it needs the other
package, it gives a program name in the mapping table, a plain word
for a concept whose counterpart here it points at, a link to our
record of behavioural departures, or a link to that package's own
site, so it carries no text and no code of the other package.

gabbro is an independent project. It is not affiliated with, endorsed
by, or sponsored by the Madagascar project or its authors; the name
Madagascar is used here only to identify that package.

Every block marked as run below is executed in ci by
`tests/docs/run_tutorials.py`, and every output shown is pasted from a
real run. The one part ci cannot run, the passive chain, says so, and
says where and at what size we ran it.

## Before we start

From the root of a built checkout (`docs/getting-started.md`), with
`GB_DATAPATH` set as that page asks, we put the tools on `PATH` and
the package on `PYTHONPATH`, copy one of our examples into a directory
of our own, and work there, so the checkout stays clean:

<!-- run -->
```sh
export PATH="$PWD/build-make:$PATH"     # the tools, and the gb verbs
export PYTHONPATH="$PWD/python"         # import gabbro, no install needed
mkdir -p ~/gb-migrating
cp -R examples/shot_gather ~/gb-migrating/
cd ~/gb-migrating
```

## Tool names

This section gives the naming rule and every pair of names we claim.

A program there takes an `sf` prefix and a tool here takes a `gb`
prefix. Where we claim a counterpart, the rest of the name is the
same, so `sfwindow` there is `gbwindow` here. Every tool here also
answers to `gb` followed by its name, so `gbwindow` and `gb window` are
one program (`docs/getting-started.md`, "One binary, two kinds of
name").

We claim a counterpart for a name only when two sources agree: the
tool inventory of `PLAN.md` sect. 5.4, which lists the names the two
packages share, and the tools in `tools/` today. Fifty-two names pass
both, and each row below links to the tool's generated manual. For one
of them, `taper`, our record of departures names the counterpart
differently, so its row points there rather than repeat it.

A shared name is not a promise of shared behaviour. Before porting a
call, we read the tool's manual and its entry in
[`docs/m8r-differences.md`](../m8r-differences.md), when it has one.

| there | here |
|---|---|
| `sfadd` | [`gbadd`](../tools/add.md) |
| `sfagc` | [`gbagc`](../tools/agc.md) |
| `sfattr` | [`gbattr`](../tools/attr.md) |
| `sfbandpass` | [`gbbandpass`](../tools/bandpass.md) |
| `sfcat` | [`gbcat`](../tools/cat.md) |
| `sfclip` | [`gbclip`](../tools/clip.md) |
| `sfconvolve` | [`gbconvolve`](../tools/convolve.md) |
| `sfcorrelate` (not in Madagascar 4.2; see below) | [`gbcorrelate`](../tools/correlate.md) |
| `sfcp` | [`gbcp`](../tools/cp.md) |
| `sfcut` | [`gbcut`](../tools/cut.md) |
| `sfdd` | [`gbdd`](../tools/dd.md) |
| `sfdeco` (not in Madagascar 4.2; see below) | [`gbdeco`](../tools/deco.md) |
| `sfdip` | [`gbdip`](../tools/dip.md) |
| `sfdisfil` | [`gbdisfil`](../tools/disfil.md) |
| `sfdix` | [`gbdix`](../tools/dix.md) |
| `sfenvelope` | [`gbenvelope`](../tools/envelope.md) |
| `sffft1` | [`gbfft1`](../tools/fft1.md) |
| `sffft3` | [`gbfft3`](../tools/fft3.md) |
| `sffilter` (not in Madagascar 4.2; see below) | [`gbfilter`](../tools/filter.md) |
| `sfgain` (not in Madagascar 4.2; see below) | [`gbgain`](../tools/gain.md) |
| `sfheadermath` | [`gbheadermath`](../tools/headermath.md) |
| `sfhistogram` | [`gbhistogram`](../tools/histogram.md) |
| `sfin` | [`gbin`](../tools/in.md) |
| `sfinmo` | [`gbinmo`](../tools/inmo.md) |
| `sfinterleave` | [`gbinterleave`](../tools/interleave.md) |
| `sfmask` | [`gbmask`](../tools/mask.md) |
| `sfmath` | [`gbmath`](../tools/math.md) |
| `sfmutter` | [`gbmutter`](../tools/mutter.md) |
| `sfnmo` | [`gbnmo`](../tools/nmo.md) |
| `sfnoise` | [`gbnoise`](../tools/noise.md) |
| `sfpad` | [`gbpad`](../tools/pad.md) |
| `sfput` | [`gbput`](../tools/put.md) |
| `sfpwd` | [`gbpwd`](../tools/pwd.md) |
| `sfpwsmooth` | [`gbpwsmooth`](../tools/pwsmooth.md) |
| `sfquantile` | [`gbquantile`](../tools/quantile.md) |
| `sfresamp` | [`gbresamp`](../tools/resamp.md) |
| `sfreverse` | [`gbreverse`](../tools/reverse.md) |
| `sfrotate` | [`gbrotate`](../tools/rotate.md) |
| `sfscale` | [`gbscale`](../tools/scale.md) |
| `sfslant` | [`gbslant`](../tools/slant.md) |
| `sfsmooth` | [`gbsmooth`](../tools/smooth.md) |
| `sfsort` | [`gbsort`](../tools/sort.md) |
| `sfspike` | [`gbspike`](../tools/spike.md) |
| `sfspray` | [`gbspray`](../tools/spray.md) |
| `sfstack` | [`gbstack`](../tools/stack.md) |
| `sfstretch` | [`gbstretch`](../tools/stretch.md) |
| another name, recorded in [the differences page](../m8r-differences.md) | [`gbtaper`](../tools/taper.md) |
| `sfthreshold` | [`gbthreshold`](../tools/threshold.md) |
| `sftransp` | [`gbtransp`](../tools/transp.md) |
| `sfvelan` | [`gbvelan`](../tools/velan.md) |
| `sfwavelet` (not in Madagascar 4.2; see below) | [`gbwavelet`](../tools/wavelet.md) |
| `sfwindow` | [`gbwindow`](../tools/window.md) |

Five names of the table, `sfcorrelate`, `sfdeco`, `sffilter`,
`sfgain` and `sfwavelet`, are not programs of the Madagascar 4.2
we checked the table against on 2026-12-03: they come from this
project's plan, and an installation of another version may or may
not have them. The tools they point to stand on their own manuals.

Thirty-eight tools here have no counterpart claimed in this guide,
which with the fifty-two above makes the 90 that `gb list` prints on
the date above:
[`gbbackproject`](../tools/backproject.md),
[`gbbeamsteer`](../tools/beamsteer.md),
[`gbconvert`](../tools/convert.md),
[`gbdatavec`](../tools/datavec.md),
[`gbddreloc`](../tools/ddreloc.md),
[`gbdeburst`](../tools/deburst.md),
[`gbdetrend`](../tools/detrend.md),
[`gbdispersion`](../tools/dispersion.md),
[`gbeikonal`](../tools/eikonal.md),
[`gbelevslice`](../tools/elevslice.md),
[`gbeventmask`](../tools/eventmask.md),
[`gbftan`](../tools/ftan.md),
[`gbgraph`](../tools/graph.md),
[`gbgrey`](../tools/grey.md),
[`gbhypoloc`](../tools/hypoloc.md),
[`gbjointvs`](../tools/jointvs.md),
[`gbmembrane`](../tools/membrane.md),
[`gbnoisecorr`](../tools/noisecorr.md),
[`gbnoisesrc`](../tools/noisesrc.md),
[`gboffgather`](../tools/offgather.md),
[`gbpairasym`](../tools/pairasym.md),
[`gbpickdisp`](../tools/pickdisp.md),
[`gbpickheatmap`](../tools/pickheatmap.md),
[`gbpickpanel`](../tools/pickpanel.md),
[`gbpsd`](../tools/psd.md),
[`gbrayleigh`](../tools/rayleigh.md),
[`gbraytomo`](../tools/raytomo.md),
[`gbrecovery`](../tools/recovery.md),
[`gbrefrhead`](../tools/refrhead.md),
[`gbsegment`](../tools/segment.md),
[`gbsrclocate`](../tools/srclocate.md),
[`gbttfield`](../tools/ttfield.md),
[`gbvelbody`](../tools/velbody.md),
[`gbvolgrid`](../tools/volgrid.md),
[`gbvsgate`](../tools/vsgate.md),
[`gbwiggle`](../tools/wiggle.md),
[`gbwinselect`](../tools/winselect.md), and
[`gbzerocross`](../tools/zerocross.md). The differences page has
entries for `convert`, `grey`, `wiggle`, and `graph`.

Where a program there has no row, we look for our tool by the job
rather than by the name. `gb find` searches the names, summaries, and
parameters of every tool:

<!-- run -->
```sh
gb find quadrature
```

<!-- expect -->
```text
gbenvelope    The envelope of each trace, or its Hilbert quadrature.
  hilbert=  write the quadrature trace H(x) instead of the envelope
```

`gb list` prints every tool with its summary, and `gb doc <tool>`
prints one manual. When no tool does the job, a flow runs a python
function as a task (next section), and
`docs/tutorials/04-first-tool.md` adds a tool.

## A project becomes a flow

This section shows how a project's processing moves. There, a
project's processing lives in a build file; here it lives in
`flow.py`, a python module that defines one function, `build(f)`. The
engine imports the module and calls `build` with a flow object, and
we declare tasks on that object (ADR 0010). Here we show the move on
two flows of our own: the shot gather example of this repository, run
step by step, and the passive chain of the sibling package, the larger
case. [From an SConstruct to a flow.py](build-file-to-flow.md) shows a
small project written both ways, line by line.

### The shot gather example

`examples/shot_gather/` makes a synthetic shot gather, windows it,
filters it, and draws it; its `README.md` states what it shows and its
`check.py` holds the outputs to a known answer. The file opens with
its imports (`from gabbro import tools as T` and
`from gabbro.flow import Task`), a dictionary `CFG` that holds every
number the example depends on, and `draw(inputs, output, params)`, a
python function that draws the figure. Then comes `build(f)`, shown
here without its docstring:

<!-- run -->
```sh
cd shot_gather
sed -n '/^def build/,$p' flow.py
```

<!-- expect -->
```python
def build(f):
    c     = CFG
    grid  = dict(n1=c['nt'], n2=c['nx'], d1=c['dt'], d2=c['dx'], o2=c['ox'],
                 label2='Offset')
    k1    = ','.join(str(round(t / c['dt']) + 1) for t in c['t0'])
    mag   = ','.join(str(a) for a in c['amp'])
    half  = c['nw'] // 2
    pulse = f"{c['adir']}*exp(-((x1-x2/{c['vdir']})/{c['wdir']})^2)"

    wav    = f.run('wavelet.rsf', pipeline=[
        T.wavelet(n1=c['nw'], d1=c['dt'], o1=-half * c['dt'], t0=0.0,
                  freq=c['freq'])])
    refl   = f.run('refl.rsf', pipeline=[
        T.spike(nsp=len(c['t0']), k1=k1, mag=mag, **grid),
        T.inmo(v=c['vrms'])])
    direct = f.run('direct.rsf', pipeline=[T.math(result=pulse, **grid)])
    spikes = f.run('events.rsf', inputs=[refl, direct], pipeline=[T.add()])
    clean  = f.run('clean.rsf', inputs=[spikes, wav],
                   pipeline=[T.convolve()])
    noisy  = f.run('noisy.rsf', inputs=[clean],
                   pipeline=[T.noise(seed=c['seed'], var=c['var'])])

    wind = f.map('{stem}-wind.rsf', [clean, noisy],
                 pipeline=[T.window(max1=c['tmax'], n2=c['ntr'])])
    filt = f.map('{stem}-filt.rsf', wind,
                 pipeline=[T.bandpass(flo=c['flo'], fhi=c['fhi'],
                                      nlo=c['order'], nhi=c['order'],
                                      pad=True)])

    png = f.add(Task(name='draw', tool='py',
                     inputs=[wind[1].output, filt[1].output],
                     output='shot.png', action=draw,
                     params={'titles': ['windowed', 'windowed and filtered'],
                             'size': c['size'], 'dpi': c['dpi'],
                             'clip': c['clip']}))
    f.result('shot', [filt[1], png])
```

Each construct does one job:

| in `flow.py` | the job it does |
|---|---|
| `build(f)` | declares every task of the project; the file is plain python, so we can import it and test it like any module |
| `CFG` | holds every number in one place, so a change is one edit, and `check.py` reads its known answers from the same place |
| `f.run('refl.rsf', pipeline=[...])` | declares one output and the tool stages that make it, the job of a build rule; the stages run as one shell pipe, so the spikes before `inmo` never reach disk |
| `inputs=[refl, direct]` | draws the edges of the graph: the task one `f.run` returns is the input of the next. Every input reaches the first tool of the pipeline by position, unless a parameter of a stage names it, so a file that tool does not read is refused when the flow is read: an input is what the tool reads, never a way to order two tasks |
| `T.spike(...)`, `T.window(...)` | typed stages, generated from each tool's `tool.toml`; a misspelled parameter is refused when the flow is read, before anything runs |
| `f.map('{stem}-wind.rsf', [clean, noisy], pipeline=[...])` | runs one pipeline over a list of inputs, one task and one output per element (`wind-0`, `wind-1`); the SLURM executor submits such a group as one array |
| `f.add(Task(..., action=draw))` | runs a python function as a task, for work no tool does; here it draws `shot.png` with `gabbro.plot` |
| `f.result('shot', [...])` | names the outputs the flow exists for, which `gb status` reports on; the picture itself is an ordinary task, so the job of a result figure there is split in two here |

`gb plan` reads the flow and says what a run would do, and why,
without running anything; `--tree` draws the graph:

<!-- run -->
```sh
gb plan --tree
```

<!-- expect -->
```text
wavelet                   run  this task has not run before
`-- clean                 run  upstream events and wavelet will rebuild
    |-- noisy             run  upstream clean will rebuild
    |   `-- wind-1        run  upstream noisy will rebuild
    |       |-- filt-1    run  upstream wind-1 will rebuild
    |       |   `-- draw  run  upstream wind-1 and filt-1 will rebuild
    |       `-- draw      ...  shown above
    `-- wind-0            run  upstream clean will rebuild
        `-- filt-0        run  upstream wind-0 will rebuild
refl                      run  this task has not run before
`-- events                run  upstream refl and direct will rebuild
    `-- clean             ...  shown above
direct                    run  this task has not run before
`-- events                ...  shown above
11 of 11 task(s) would run
```

`gb run` brings every output up to date. Each output gets a
`.prov.json` sidecar beside it that records the tools, parameters, and
input digests it was made from (`docs/guide/rebuild-model.md`):

<!-- run -->
```sh
gb run
ls shot.png* noisy-wind-filt.rsf*
```

<!-- output -->
```text
local pool: 2 cpus (4 usable here, less 2 for the driver); --jobs N overrides
11 task(s) ran, 0 up to date
noisy-wind-filt.rsf
noisy-wind-filt.rsf.prov.json
shot.png
shot.png.prov.json
```
<!-- expect: 11 task(s) ran, 0 up to date -->
<!-- expect: noisy-wind-filt.rsf.prov.json -->
<!-- expect: shot.png.prov.json -->

The first line depends on the machine: the local budget is the usable
cpus less two, which the driver keeps for itself
(`docs/guide/resources-and-executors.md`). A second run finds every
output current and runs nothing:

<!-- run -->
```sh
gb run
```

<!-- output -->
```text
local pool: 2 cpus (4 usable here, less 2 for the driver); --jobs N overrides
0 task(s) ran, 11 up to date
```
<!-- expect: 0 task(s) ran, 11 up to date -->

We lower the bandpass's high corner from 45 to 40 Hz, one edit in
`CFG`, and ask the engine what that changes. `gb why` takes a task
name or an output path and walks back to the cause:

<!-- run -->
```sh
sed -i.bak "s/'fhi'   : 45.0/'fhi'   : 40.0/" flow.py
gb plan
gb why shot.png
```

<!-- expect -->
```text
ok    wavelet
ok    refl
ok    direct
ok    events
ok    clean
ok    noisy
ok    wind-0
ok    wind-1
run   filt-0   stage 1 (bandpass): param fhi changed (45.0 -> 40.0)
run   filt-1   stage 1 (bandpass): param fhi changed (45.0 -> 40.0)
run   draw     upstream filt-1 will rebuild
3 of 11 task(s) would run
draw will rebuild because:
  upstream filt-1 will rebuild
  ... which rebuilds because:
    stage 1 (bandpass): param fhi changed (45.0 -> 40.0)
```

Only the two filtered windows and the figure rebuild. The gather and
the windows did not change, so they stay:

<!-- run -->
```sh
gb run
```

<!-- output -->
```text
local pool: 2 cpus (4 usable here, less 2 for the driver); --jobs N overrides
3 task(s) ran, 8 up to date
```
<!-- expect: 3 task(s) ran, 8 up to date -->

`gb repro` reruns the flow in a scratch tree apart from this one and
compares every output with the digest its sidecar recorded (ADR
0021). Every output here reproduces bit for bit:

<!-- run -->
```sh
gb repro
```

<!-- output -->
```text
repro: rerunning 11 task(s) in /tmp/gb-tutorials-yeyoic0p/gb-migrating/shot_gather/.gabbro/repro-20260926-155001
local pool: 2 cpus (4 usable here, less 2 for the driver); --jobs N overrides
11 task(s) ran, 0 up to date
reproduced    wavelet
reproduced    refl
reproduced    direct
reproduced    events
reproduced    clean
reproduced    noisy
reproduced    wind-0
reproduced    wind-1
reproduced    filt-0
reproduced    filt-1
reproduced    draw
repro: 11 of 11 reproduced
```
<!-- expect: reproduced    draw -->
<!-- expect: repro: 11 of 11 reproduced -->

The first line names the scratch tree, which depends on where and when
the rerun ran; `gb repro` removes it when every output reproduces, and
keeps it for inspection when one does not.

`gb clean` removes every output and its sidecar, and keeps the flow and
the cache:

<!-- run -->
```sh
gb clean
ls
```

<!-- expect -->
```text
removed 22 file(s)
README.md
check.py
flow.py
flow.py.bak
```

`gb clean --all` removes the cache as well.

### The passive chain, the larger case

The passive chain is the ambient-noise processing of the sibling
package, `gabbro-passive`
(<https://github.com/gabbro-ca/gabbro-passive>; `docs/install.md`
says how to build it beside the core), written as one flow:
`examples/wa_dnr/flow.py` in that repository. It is larger on every
count: 119 tasks, raw inputs brought in from outside the flow, a
fan-out over components, bands, and blocks, pipelines of three stages,
four python actions, and a fold of the lag axis. We describe it from
its `flow.py` as of the sibling's commit `8c632ae` and quote only the
lines we need; the line numbers are that file's. Every value it uses,
the data directory included, is read from `wa_dnr.json` beside it,
which takes the directory from `WA_DNR_ROOT`.

**Raw inputs.** The three component cubes, the station coordinates,
and an earthquake catalogue come in through `f.fetch`, the job of
fetched data. A fetched file is trusted: hashed once and not rehashed
until `--verify=hash`, so a large raw archive costs one read (lines
112 to 114):

```python
    raw    = {c: f.fetch(str(root / f'{c}.rsf')) for c in comps}
    coords = f.fetch(str(root / cfg['coords']))
    cat    = f.fetch(str(root / cfg['catalog']))
```

**Pipelines, and a fan-out by loop.** For each component, a python
loop declares the same three tasks. The first is a pipeline of three
stages that runs as one pipe, so the windowed and filtered
intermediates never reach disk (lines 135 to 139):

```python
    for c in comps:
        dec[c] = f.run(f'dec_{c}.rsf', inputs=[raw[c]], pipeline=[
            ('window',   dict(f2=w0, n2=nw, f3=s0, n3=ns)),
            ('bandpass', dict(fhi=cfg['decimate']['fhi'])),
            ('window',   dict(j1=j1))])
```

The stages here are bare `(tool, params)` pairs rather than the typed
wrappers; the engine checks both forms against each tool's declared
interface at plan time. The same loop shape makes the 63 dispersion
panels, seven bands by nine component blocks (lines 212 to 220):

```python
    for band, (flo, fhi) in cfg['bands'].items():
        bp = f.run(f'sym9_{band}.rsf', inputs=[sym], resources=one,
                   pipeline=[('bandpass', dict(flo=flo, fhi=fhi))])
        for b, name in enumerate(blocks):
            panels.append(f.run(f'disp_{name}_{band}.rsf', inputs=[bp],
                                resources=one, pipeline=[
                ('window',     dict(min1=0, f3=b, n3=1)),
                ('dispersion', dict(vmin=dp['vmin'], vmax=vmax, nv=nv,
                                    fmin=dp['fmin'], fmax=dp['fmax']))]))
```

The flow fans out with python loops of `f.run` rather than with
`f.map`, because `f.map` runs one pipeline with one set of parameters
over a list of inputs, and these tasks differ in their parameters:
each band has its own corners, and each block its own index in
`f3=b`. The shot gather above is the case `f.map` fits.

**Python actions.** Four steps have no tool: the earthquake windows
from the catalogue, the complement of a window selection, the
fold-aware stack, and a picked curve rewritten as the picker's
reference. Each is a function `action(inputs, output, params)` in
`steps.py` beside the flow, declared as a task (lines 153 to 156):

```python
    eq = f.add(Task(name='eq', tool='eq_windows', inputs=[cat],
                    output='eq.rsf', action=steps.eq_windows, resources=one,
                    params=dict(win0=cfg['win0'], wlen=wlen, first=w0, count=nw,
                                thr=sel['eq_thr'], coda=sel['eq_coda'])))
```

The engine keys an action by its source and the source of what it
reaches in the flow's own directory, so editing the function reruns
its task (`docs/guide/rebuild-model.md`, "Tasks backed by python
callables").

**The fold.** `offgather` writes the offset gathers and, beside them,
their fold: for each receiver and offset bin, the count of master
stations that fell in it. The action `fold_stack` averages each bin
over the receivers whose fold there is nonzero. The stack
is then folded about zero lag: `reverse` flips the lag axis and leaves
the header alone (`opt=False`), so the flipped stack stays on the
stack's own grid, and `add` averages the two,
$s_{\mathrm{sym}}(t) = \tfrac{1}{2}\thinspace[\thinspace s(t) + s(-t)\thinspace]$ (lines 195 to
203):

```python
    stk = f.add(Task(name='stk9', tool='fold_stack', inputs=[g9.output],
                     output='stk9.rsf', action=steps.fold_stack, resources=one,
                     params=dict(fold='fold9.rsf')))
    ## the fold: the lags flipped on the stack's own grid (opt=n), so
    ## add sums lag t with lag -t on one axis, which it now requires
    rev = f.run('rev9.rsf', inputs=[stk], resources=one,
                pipeline=[('reverse', dict(which=1, opt=False))])
    sym = f.run('sym9.rsf', inputs=[stk, rev], resources=one,
                pipeline=[('add', dict(scale='0.5,0.5'))])
```

**Named outputs, resources, results.** `convert`, `pickdisp`, and
`raytomo` write named files rather than a stream, so each is a plain
`Task` with `tool=` set, its tool registered once with
`f.tool(f.resolver(...))` (lines 230 to 240 and 250 to 274). Every
task declares what it uses with `Resources`: the per-component
pipelines take `cpus` from the config, the small tasks one core each
(`docs/guide/resources-and-executors.md`). `f.result` names four
results: the dispersion panels, the SEG-Y files, the gathers, and the
velocity map.

**Running it.** ci does not run this part: it needs the sibling's
build (`gbxcorr`) on `PATH` beside ours, and this repository's ci does
not build the sibling. We ran it on 2026-09-26 on a four-core Linux
machine, with this repository at `fb901a2`, the example taken from the
sibling's commit `8c632ae`, and `gbxcorr` from a build of the sibling's
checkout, on the synthetic its `make_synthetic.py` writes at its
default size: three components, each $6$ stations by $8$ windows by
$6000$ samples at $0.02$ s. `CORE` and `PASSIVE` below are the two
checkouts, each built. The commands, in a fresh home directory, and
what they printed:

```sh
export PATH="$CORE/build-make:$PASSIVE/build:$PATH"
export PYTHONPATH="$CORE/python"
mkdir -p ~/passive && cd ~/passive
git -C "$PASSIVE" archive 8c632ae examples/wa_dnr | tar -x
cd examples/wa_dnr
python3 make_synthetic.py ~/wa_raw | sed "s|$HOME|~|"
export WA_DNR_ROOT=~/wa_raw WA_DNR_GPUS=0
gb plan | tail -n 4
gb run --jobs 4
gb plan | tail -n 1
```

```text
wrote 6 stations by 8 windows by 6000 samples to ~/wa_raw
run   ref         upstream ref_curve will rebuild
run   picks       upstream c9 will rebuild
run   map         upstream picks will rebuild
119 of 119 task(s) would run
local pool: 4 cpus (--jobs)
119 task(s) ran, 0 up to date
0 of 119 task(s) would run
```

`WA_DNR_GPUS=0` tells the flow there is no card, so the correlator
runs on the cpu. The sequence took 3 min 36 s of wall time, and
`pickdisp`, the two-station picker, took 193 s of that by the elapsed
time its sidecar records, so at this size the chain runs in minutes
rather than in the seconds the examples of this repository take.

A parameter lives in `wa_dnr.json`, and the engine sees a change there
as a change in the parameters of the tasks that use it. We copied the
config with the tomography's L-curve sweep cut from 30 roughness
weights to 20 and pointed the flow at the copy; only the map rebuilds, and
`gb why` names the parameter:

```sh
sed 's/"neps": 30/"neps": 20/' wa_dnr.json > my.json
export WA_DNR_CONFIG=my.json
gb plan | grep -v '^ok'
gb why map.rsf
gb run --jobs 4
```

```text
run   map         param neps changed (30 -> 20)
1 of 119 task(s) would run
map will rebuild because:
  param neps changed (30 -> 20)
local pool: 4 cpus (--jobs)
1 task(s) ran, 118 up to date
```

That sequence took 6 s.

## The data

This section says what happens to the data files when a project moves:
nothing needs converting. Both packages read and write the RSF format,
and a reader of either follows the header's `in=` to the binary, so a
file written by either reads on both sides (the differences page,
["Where the binary goes"](../m8r-differences.md#where-the-binary-goes)).
The format as we implement it is specified in
[`docs/specs/rsf-v1.md`](../specs/rsf-v1.md) and explained in
[`docs/guide/data-model.md`](../guide/data-model.md).

What a reader has to learn is where our tools put a binary when they
write one. A file here is packed or split. Packed, `in="stdin"`, the
binary follows the header in one file. Split, the header is where we
named it and the binary is under `GB_DATAPATH`, in a mirror of the
header's own directory, named after the header with `@` appended. A
pipe always packs, `pack=y` packs, and any other named output splits:

<!-- run -->
```sh
cd ~/gb-migrating
gbspike n1=4 n2=2 k1=2 mag=3 pack=y > packed.rsf
gbspike n1=4 n2=2 k1=2 mag=3 > split.rsf
grep -a '^in=' packed.rsf split.rsf |
    sed "s|$GB_DATAPATH|\$GB_DATAPATH|; s|$PWD|\$PWD|"
python3 -c "
import gabbro
for name in ('packed.rsf', 'split.rsf'):
    print(name, gabbro.open(name).array.tolist())"
```

<!-- output -->
```text
packed.rsf:in="stdin"
split.rsf:in="$GB_DATAPATH$PWD/split.rsf@"
packed.rsf [[0.0, 3.0, 0.0, 0.0], [0.0, 3.0, 0.0, 0.0]]
split.rsf [[0.0, 3.0, 0.0, 0.0], [0.0, 3.0, 0.0, 0.0]]
```
<!-- expect: packed.rsf:in="stdin" -->
<!-- expect: split.rsf:in="$GB_DATAPATH -->
<!-- expect: packed.rsf [[0.0, 3.0, 0.0, 0.0], [0.0, 3.0, 0.0, 0.0]] -->
<!-- expect: split.rsf [[0.0, 3.0, 0.0, 0.0], [0.0, 3.0, 0.0, 0.0]] -->

The mirror path spells out where the header is. Here that is
`$GB_DATAPATH` followed by the header's absolute directory, because
this ran outside the home directory; a header under the home directory
maps to `$GB_DATAPATH/myhome/` and its path below home; a top-level
`myhome`, `myhome_` and so on outside the home takes one underscore
more, so the two never meet. The two files
hold the same values, since a reader follows `in=` and nothing else.

A named output with neither `GB_DATAPATH` nor `pack=y` is refused,
naming both, rather than written somewhere we did not choose. Our
tools read no other variable to place a binary:

<!-- run: refuses -->
```sh
env -u GB_DATAPATH gbspike n1=4 n2=2 out=nowhere.rsf
```

<!-- expect -->
```text
spike: no GB_DATAPATH for the binary: set GB_DATAPATH to a scratch directory, or pack=y for one self-contained file (binary=beside puts it beside 'nowhere.rsf')
```

`GB_DATAPATH` is a scratch directory of our own, set once in the
shell's startup file, and `gb orphans` lists the binaries under it
whose header is gone (`docs/guide/setup-details.md`, "Where are my
binaries, and what is orphaned", and ADR 0013). A file that must
travel, or outlive a scratch purge, is written with `pack=y`.

## What does not exist here, and why

This section lists what a reader will look for and not find, and what
we have instead. Each absence is a decision, recorded where it was
made.

**A counterpart for every program.** Coverage one for one is not a
goal (`PLAN.md` sect. 2.3): we aim at about 120 tools, the core
registry holds 90 on the date above, and a program with no row in the table above
has no counterpart claimed here. What we have instead is a way to fill
a gap: a python function as a task in a flow, as the passive chain
does four times, and a new tool from a `tool.toml` and a C source
(`docs/tutorials/04-first-tool.md`).

**Tools for some everyday jobs.** These are jobs a processing
session reaches for and finds no tool for here, with what we do
instead. `gb find <word>` prints nothing when nothing matches, so the
list saves the search:

| the job | here |
|---|---|
| the value of one header key, for a script (`sfget`) | `gbin --json` gives the axes and `gbattr want=max` one statistic of the samples; a key of our own is read in python, `rsf.open('f.rsf').header['key']` |
| the real part, the imaginary part or the magnitude of complex data, or complex data made from two real files (`sfreal`, `sfimag`, `sfcabs`, `sfcmplx`) | `gbmath` takes real data only (`math: float or double data only`); in python the array is complex and numpy does the rest (`docs/guide/python-cookbook.md`) |
| a derivative or a running integral along an axis (`sfderiv`, `sfcausint`) | no tool; numpy in a python task |
| picking a curve from a panel, such as the velocity of the largest semblance at each time (`sfpick`) | no general tool: `examples/velocity_analysis` picks in a python function, and `gbpickpanel` and `gbpickdisp` pick dispersion panels |
| sorting, windowing or binning traces by a header value (`sfheadersort`, `sfheaderwindow`, `sfintbin`) | no tool; one index in python, applied to the data and to the header table (`docs/guide/formats.md`) |
| contours, dots, and several plots in one figure (`sfcontour`, `sfdots`, and the vplot programs) | matplotlib, through `gabbro.plot` (`docs/guide/looking-at-data.md`) |
| migration, and modelling with the wave equation | no tool in this package |
| removing or renaming a file together with its binary (`sfrm`, `sfmv`) | a packed file is one file, so `rm` and `mv` are enough; the header of a split file can be moved and still reads its binary, and a binary whose header is gone is listed by `gb orphans` (`docs/guide/setup-details.md`) |
| reading miniSEED, HDF5 or a DAS format | not read; a reader of our own and `rsf.create` (`docs/guide/formats.md`) |

**A plotting system, and a window.** We write no plot format of our
own and read none of the other package's, and nothing here needs X11
or opens a window (`PLAN.md` sect. 5.4 and 5.7). Drawing is a solved
problem, so we produce arrays and standard picture files rather than
maintain a graphics system (`PLAN.md` sect. 2.2). `gbgrey`,
`gbwiggle`, and `gbgraph` write a PNG, PDF, or SVG file, chosen by the
extension of `out=`:

<!-- run -->
```sh
gbwavelet n1=101 d1=0.004 freq=20 |
    gbspray axis=2 n=12 d=0.05 label=Offset unit=km pack=y > gather.rsf
gbgrey out=gather.png < gather.rsf
gbwiggle out=gather.pdf < gather.rsf
gbwindow n2=1 < gather.rsf | gbgraph out=trace.svg
ls gather.png gather.pdf trace.svg
```

<!-- expect -->
```text
gather.pdf
gather.png
trace.svg
```

In python, `gabbro.plot` draws the same three pictures onto a
matplotlib Axes and returns it, so styling, composing, and saving are
matplotlib's own (ADR 0033):

<!-- run -->
```python
import gabbro
import gabbro.plot as gp
from matplotlib.axes import Axes

ax = gp.wiggle(gabbro.open('gather.rsf'), title='twelve copies')
ax.figure.savefig('gather.svg')
print(isinstance(ax, Axes), ax.get_title())
```

<!-- expect -->
```text
True twelve copies
```

**A graphical interface and a data catalogue.** There is no GUI, and
no database or catalogue of datasets (`PLAN.md` sect. 2.3). A flow and
its files are the whole state, and `gb lineage <file>` says where a
file came from, from its sidecars.

**The same bytes.** We do not aim at output identical to the other
package's (`PLAN.md` sect. 2.3). Our tools are held to independent
references within a stated tolerance (`PLAN.md` sect. 5.5), and the
differences page records where our numerics depart.

**A build-file dialect.** A flow is a python module with one function,
so it imports and tests like any module, and its verbs are the `gb`
verbs above (`PLAN.md` sect. 6, ADR 0010).

**The other package's code and prose.** Its code has no place in
this project, in any branch, and neither does its documentation
(`PLAN.md` sect. 2.3, `CLEANROOM.md`). This guide is written under the
same rule, which is why it links rather than explains.

## Where the departures are

This section points at our record of every deliberate difference in
behaviour, which we link rather than repeat, so it has one home.
[`docs/m8r-differences.md`](../m8r-differences.md) lists where a call
ported by name behaves differently here, under grammar and defaults,
strictness, numerics, where the binary goes, header formatting,
formats and plotting, and the flow engine. ADR 0025 records why the
departures are kept and why that page exists. We read a tool's entry
there before porting a call to it.

## Where to learn Madagascar

For the other package itself we give its address and nothing more:
<https://www.ahay.org/>.

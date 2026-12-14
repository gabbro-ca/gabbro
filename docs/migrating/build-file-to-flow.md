# From an SConstruct to a flow.py, side by side

Updated 2026-12-13 21:38 MST

One small processing project written twice: as the `SConstruct` a
Madagascar user writes, and as the `flow.py` that does the same here.
The build file below was written for this page; it uses only the
constructs every Madagascar user knows (`Flow`, `Plot`, `Result`, a
parameter dictionary, a loop), and the names of the programs and
their parameters were checked against the `--help` of the installed
programs. The `flow.py` is run on this page, as every page of the
migration guide is.

The project makes a gather with one reflection, records it three
times with independent noise, filters each recording, draws each, and
averages the three into the result.

## The build file

```python
##############################################################################
## a gather recorded three times, filtered, drawn, and averaged
##############################################################################
from rsf.proj import *

par = {
    'nt'  : 500,      # samples
    'dt'  : 0.004,    # [s] sampling
    'nx'  : 48,       # traces
    'dx'  : 0.025,    # [km] trace spacing
    'var' : 0.01,     # noise variance
    'flo' : 5.0,      # [Hz] low corner
    'fhi' : 30.0,     # [Hz] high corner
}

Flow('gather', None, '''
    spike n1=%(nt)d d1=%(dt)g n2=%(nx)d d2=%(dx)g
          label2=Offset unit2=km |
    math output="exp(-((x1-sqrt(0.16+x2*x2/4))*50)^2)"
    ''' % par)

shots = []
for seed in (1, 2, 3):
    filt = 'filt%d' % seed
    Flow(filt, 'gather', '''
        noise seed=%d var=%g |
        bandpass flo=%g fhi=%g
        ''' % (seed, par['var'], par['flo'], par['fhi']))
    Plot(filt, 'grey title="shot %d" font=104' % seed)
    shots.append(filt)

Flow('mean', shots, 'add ${SOURCES[1:3]} scale=0.3333,0.3333,0.3333')
Result('mean', 'grey title=mean font=104')

End()
```

## The flow

We work in a directory of our own:

<!-- run -->
```sh
export PATH="$PWD/build-make:$PATH"     # the tools, and the gb verbs
export PYTHONPATH="$PWD/python"         # import gabbro, no install needed
mkdir -p ~/gb-migrating/side-by-side && cd ~/gb-migrating/side-by-side
```

and save this as `flow.py`:

<!-- file: flow.py -->
```python
from gabbro import tools as T

par = {
    'nt'  : 500,      # samples
    'dt'  : 0.004,    # [s] sampling
    'nx'  : 48,       # traces
    'dx'  : 0.025,    # [km] trace spacing
    'var' : 0.01,     # noise variance
    'flo' : 5.0,      # [Hz] low corner
    'fhi' : 30.0,     # [Hz] high corner
}


def build(f):
    gather = f.run('gather.rsf', pipeline=[
        T.spike(n1=par['nt'], d1=par['dt'], n2=par['nx'], d2=par['dx'],
                label2='Offset', unit2='km'),
        T.math(result='exp(-((x1-sqrt(0.16+x2*x2/4))*50)^2)')])

    shots = []
    for seed in (1, 2, 3):
        filt = f.run(f'filt{seed}.rsf', inputs=[gather], pipeline=[
            T.noise(seed=seed, var=par['var']),
            T.bandpass(flo=par['flo'], fhi=par['fhi'])])
        f.run(f'filt{seed}.png', inputs=[filt], name=f'draw{seed}', pipeline=[
            T.grey(out=f'filt{seed}.png', title=f'shot {seed}')])
        shots.append(filt)

    mean = f.run('mean.rsf', inputs=shots, pipeline=[
        T.add(scale='0.3333,0.3333,0.3333')])
    f.run('mean.png', inputs=[mean], name='draw', pipeline=[
        T.grey(out='mean.png', title='mean')])
    f.result('mean', ['mean.rsf', 'mean.png'])
```

<!-- run -->
```sh
gb plan
gb run --jobs 2
```

<!-- output -->
```text
run   gather  this task has not run before
run   filt1   upstream gather will rebuild
run   draw1   upstream filt1 will rebuild
run   filt2   upstream gather will rebuild
run   draw2   upstream filt2 will rebuild
run   filt3   upstream gather will rebuild
run   draw3   upstream filt3 will rebuild
run   mean    upstream filt1, filt2 and filt3 will rebuild
run   draw    upstream mean will rebuild
9 of 9 task(s) would run
local pool: 2 cpus (--jobs)
9 task(s) ran, 0 up to date
```
<!-- expect: 9 of 9 task(s) would run -->
<!-- expect: 9 task(s) ran, 0 up to date -->

<!-- figure: mean.png -->

## Line by line

| in the `SConstruct` | in the `flow.py` |
|---|---|
| `from rsf.proj import *` | `from gabbro import tools as T`: the stages are typed functions, one per tool, and a misspelled parameter is refused when the flow is read |
| the `par` dictionary and `%` formatting into a command string | the same dictionary, its values passed as keyword arguments; nothing is formatted into a string |
| `Flow('gather', None, 'spike ... \| math ...')` | `f.run('gather.rsf', pipeline=[T.spike(...), T.math(...)])`: one task, its stages one shell pipe |
| `math output=` | `T.math(result=)`, the expression (`output=` names a file here) |
| the source `'gather'` of a rule | `inputs=[gather]`, the task `f.run` returned, which is also the edge of the graph |
| a `for` loop making one rule per shot | the same loop; `f.map` does it in one call where the stages are the same for every input, and becomes one job array under SLURM |
| `Plot(filt, 'grey ...')` | a task whose pipeline ends in `T.grey(out=...)`: the picture is a png, pdf or svg file, not a plot file. A task is named after its target's stem, so a picture beside its data takes `name=` |
| `font=104` and the other plot parameters | `title=`, `width=`, `height=`, `dpi=`; the rest is matplotlib, through `gabbro.plot` in a python function (`docs/guide/looking-at-data.md`) |
| `Flow('mean', shots, 'add ${SOURCES[1:3]} ...')` | `f.run('mean.rsf', inputs=shots, pipeline=[T.add(...)])`: every input goes to the tool in order, with no `${SOURCES}` to write |
| `Result('mean', ...)` | a picture task and `f.result('mean', [...])`, which names what the flow is for and what `gb status` reports on |
| `End()` | nothing: `build(f)` returning is the end |
| `scons` | `gb run` |
| `scons -n` | `gb plan` (`--tree` draws the graph); `gb run --dry-run` lists the same with each command |
| `scons -c` | `gb clean` |
| `scons mean.vpl` (one target) | `gb run mean.png`: the picture and what it is made from, and nothing else. `gb why mean.png` says what that target waits for |
| `scons -j 4` | `gb run --jobs 4` |

Two things change with no line of their own. A task reruns when
anything it was made from changes, its tools' binaries and its
parameters included, never because a file time moved
(`docs/guide/rebuild-model.md`); and every output gets a sidecar,
`mean.rsf.prov.json`, that says how it was made. Where a habit of the
build file has no line in this table, the table of the differences
page, "The flow engine replaces SConstruct", says what replaces it,
and "Parameters with another name" there lists the parameters a
ported call meets under another name.

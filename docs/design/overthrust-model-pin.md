# The SEG/EAGE 3D Overthrust model: source pin

**Status:** pinned 2026-09-13. The maintainer replaced Marmousi
with Overthrust as phase 7's imaging test model on that date, on
the grounds that Marmousi is not a good model. This document is
the source pin the phase 7 handoff sect. 2 requires ("pin a
source and a hash in the review packet the day it is first
fetched"). Nothing is vendored: the files below are fetched to
scratch and verified against these hashes, per the test-data
direction of 2026-09-08 (use real data black-box, commit
nothing).

## The canonical source is dead

The SEG wiki names the AWS bucket `open.source.geoscience` as the
download for the SEG/EAGE models CD, and every path under it now
returns **403 AccessDenied**, verified 2026-09-13 on the bucket
root, on a prefixed listing, and on four direct keys including
the two documented tarballs:

    https://s3.amazonaws.com/open.source.geoscience/open_data/seg_eage_models_cd/Overthrust_3D_CD1.tar.gz   403
    https://s3.amazonaws.com/open.source.geoscience/open_data/seg_eage_models_cd/Overthrust_3D_CD2.tar.gz   403
    https://s3.amazonaws.com/open.source.geoscience/open_data/seg_eage_models_cd/Salt_Model_3D.tar.gz       403

`wiki.seg.org` and `software.seg.org` also return 403 to a
non-browser client, so the wiki's own instructions could not be
read directly. This is the same rot that cost phase 6 a day on
dead Teapot and Stratton buckets, and it is the argument for
pinning on the day of first fetch rather than at the day of use.

## The pinned source

GeoAzur's WIND group serves the model as raw binary grids and is
live. The listing page is

    https://www.geoazur.fr/WIND/bin/view/Main/Data/Overthrust

but the URLs it advertises under `/WIND/pub/nfs/...` return a 207
byte javascript interstitial, not data. The interstitial rewrites
the path segment `nfs` to `nfs/security0`, and that rewritten
path serves the bytes. **Fetch from the rewritten path directly:**

    base=https://www.geoazur.fr/WIND/pub/nfs/security0/GEOMODELS/Overthrust

| file | grid (x,y,z) | spacing | bytes | sha256 |
|---|---|---|---|---|
| `fvp` | 801 x 801 x 187 | 25 m | 479,917,548 | `8b4c7542a0691002a8dbf0995557439f27670ebe3f3c3c5db039ce783e157a22` |
| `fvp.r50` | 401 x 401 x 94 | 50 m | 60,461,176 | `926a353ca4cb4f3829a77119ce2cadd46287b96ad6c2f3187500c21bad7c4d28` |
| `overthrust2D` | 801 x 187 | 25 m | 599,148 | `ae2ba9104b49506a9d3afc0e00a3493e3c7ec30e48ce769593ca556f18324a56` |

All three fetched and hashed 2026-09-13. `fvp` carries a
Last-Modified of 2020-11-30, `fvp.r50` of 2021-07-01.

`overthrust2D` is the 2D section at `i3=455`, which is the slice
to develop against before any 3D run.

## Verification performed

- **Sizes are exact.** Each file's byte count equals its declared
  grid times 4, with no header and no padding: 801*801*187*4 =
  479,917,548; 401*401*94*4 = 60,461,176; 801*187*4 = 599,148. A
  raw grid with no header is the format, confirmed by arithmetic
  rather than assumed.
- **Byte order is little-endian `float32`.** Read as big-endian
  the array is all NaN, which settles it. Note this is the
  opposite of the SEG-Y convention the formats layer defaults to,
  so the reader for this model states its byte order explicitly.
- **Values match the publisher's own statement.** GeoAzur states
  `V_min, V_max = 2178.83447 6000.00000` for `fvp`; the fetched
  file reads 2178.8345 and 6000.0000. This is content
  verification, not merely a successful download.
- **The section is physical.** `overthrust2D` runs 2365 to 6000
  m/s, the shallowest row 2365 to 3221 m/s and the deepest row a
  uniform 6000 m/s basement.

## License and citation

Unresolved, and it does not block use. GeoAzur states no license
and requires the citation

> Aminzadeh, F., Jean, B., and Kunz, T., 1997, 3-D Salt and
> Overthrust models: SEG/EAGE 3-D Modeling Series No. 1.

Secondary sources report the SEG wiki placing the models under
CC-BY-4.0, which could not be confirmed because the wiki 403s to
a non-browser client. **Confirm the wiki's license statement from
a browser before any figure made from this model is published**,
and record the answer here.

The distinction that matters: gabbro does not redistribute the
model. It is fetched to scratch, verified against the hashes
above, and never committed, so the dependency policy's Apache-2.0
compatibility question does not arise. A citation obligation for
published figures does, and the Aminzadeh reference satisfies it.

## Open: the exit criterion no longer reads

PLAN sect. 8's phase 7 exit said "RTM on the Marmousi model
reproduces the published image." Marmousi has a canonical
published migrated image to compare against; Overthrust does not,
being distributed as a velocity model whose published results are
velocity-macro-model and FWI studies. Swapping the model leaves
the criterion pointing at a figure that does not exist.

The criterion needs restating before the RTM work begins. It is a
maintainer decision, not a drafting one. See the To do below.

## To do

- Restate the phase 7 RTM exit criterion in PLAN sect. 8 so it is
  measurable against Overthrust. The recommendation, for the
  maintainer to accept or replace: RTM of the `overthrust2D`
  section must correlate with the band-limited reflectivity
  derived from the true model above a stated threshold, and must
  resolve the thrust-fault geometry. That is self-contained,
  reproducible, and depends on no external figure that can rot.
- Confirm the CC-BY-4.0 claim from a browser and record it above.
- Re-verify these hashes at first use. A pin records what was
  served on one day; it does not keep the server honest.

## References

- GeoAzur WIND Overthrust page:
  `https://www.geoazur.fr/WIND/bin/view/Main/Data/Overthrust`
- SEG wiki (403 to non-browser clients, 2026-09-13):
  `https://wiki.seg.org/wiki/SEG/EAGE_Salt_and_Overthrust_Models`
- Aminzadeh, Jean, and Kunz, 1997, SEG/EAGE 3-D Modeling Series
  No. 1.

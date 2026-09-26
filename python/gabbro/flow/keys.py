# the task key.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, August 2026.
# Updated September 2026.
#
# Copyright 2026 The gabbro authors
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
'''
the task key.

    key = H( tool_identity || canonical_params || input_digests
             || env_subset || engine_version )

PLAN.md sect. 6.4. All five components are here from the first commit,
because the throwaway spike had four and the missing ones showed up as
four failures in the Phase 3 perturbation suite before any of this was
written. See tests/flow/scenarios.py, which is the specification.

Each component earns its place:

  tool_identity    a tool that changed underneath a cached result must
                   invalidate it, and a version string alone does not
                   catch a rebuilt binary
  canonical_params sorted, with declared defaults resolved in, so that
                   stating a default and omitting it are the same flow
  input_digests    content, tiered through a stat fingerprint, because
                   hashing hundreds of gigabytes per invocation is not
                   a cache
  env_subset       an explicit allowlist. never the whole environment,
                   which would guarantee a permanent miss
  engine_version   a blunt instrument for when the key's own meaning
                   changes. bumping it invalidates the world
'''
import hashlib
import json

## raise only when the meaning of a key changes, since every cached
## result in existence stops matching.
ENGINE_VERSION = '1'


def canonical_params(params, defaults=None):
    '''declared defaults underneath, the flow's own values on top.

    this is what makes `window(n1=400)` and `window(n1=400, squeeze=True)`
    the same task when squeeze defaults to True. a parameter the tool
    does not declare a default for is absent when the flow omits it, so
    dropping such a parameter does change the key.
    '''
    merged = dict(defaults or {})
    merged.update(params or {})
    return merged


def cli_params(params):
    '''params as a command line renders them: every value text,
    bools as the y/n the generated wrappers use.

    the key for a binary-backed task sees exactly this rendering,
    because this is what the tool sees: an int spelling, its string
    spelling, and a declared default stated in either python type
    are all the same task. an action-backed task is keyed raw, since
    the callable receives the python objects themselves.
    '''
    return {k: ('y' if v is True else 'n' if v is False else str(v))
            for k, v in (params or {}).items()}


def env_subset(allowlist, env):
    '''the part of the environment a task is allowed to notice.'''
    return {k: env[k] for k in sorted(allowlist or ()) if k in env}


def tool_identity(tool_id, binary_hash):
    '''name and version, plus what the binary actually contains.

    the hash is what catches a tool rebuilt in place without its version
    being touched, which is the ordinary case during development and the
    one a version string silently gets wrong.
    '''
    return {'id': tool_id, 'binary': binary_hash}


def key_of_parts(parts):
    '''sorted-key json so that ordering is never part of the key.'''
    blob = json.dumps(parts, sort_keys=True, separators=(',', ':'),
                      default=str).encode()
    return hashlib.blake2b(blob, digest_size=16).hexdigest()


def compute(tool_id, binary_hash, params, defaults, input_digests,
            allowlist, env, engine_version=ENGINE_VERSION):
    return key_of_parts({
        'engine_version': engine_version,
        'tool':           tool_identity(tool_id, binary_hash),
        'params':         canonical_params(params, defaults),
        'inputs':         list(input_digests),
        'env':            env_subset(allowlist, env),
    })


def _fmt(v):
    '''a value as `why` shows it: strings bare, since on a command
    line they were never quoted to begin with.'''
    return v if isinstance(v, str) else repr(v)


def _param_diff(old_p, new_p):
    out = []
    for k in sorted(set(old_p) | set(new_p)):
        if old_p.get(k) != new_p.get(k):
            if k not in new_p:
                out.append(f'param {k} removed (was {_fmt(old_p[k])})')
            elif k not in old_p:
                out.append(f'param {k} added ({_fmt(new_p[k])})')
            else:
                out.append(f'param {k} changed '
                           f'({_fmt(old_p[k])} -> {_fmt(new_p[k])})')
    return out


def _stage_label(tool_entry, i):
    tid = (tool_entry or {}).get('id', '')
    base = tid.split('@')[0]
    return f'stage {i + 1} ({base})' if base else f'stage {i + 1}'


def _short(digest):
    '''enough of a digest to tell two apart by eye.'''
    return str(digest)[:12] if digest else 'none'


def _moved(old, new):
    '''old -> new, for an input digest. an rsf input's digest is
    header+binary; when one half is unchanged the phrase names the
    half that moved, so a binary edited behind an untouched header
    reads as "binary", not as two identical prefixes.'''
    o, n = str(old).split('+'), str(new).split('+')
    if len(o) == 2 and len(n) == 2:
        if o[0] == n[0]:
            return f'binary {_short(o[1])} -> {_short(n[1])}'
        if o[1] == n[1]:
            return f'header {_short(o[0])} -> {_short(n[0])}'
    return f'{_short(old)} -> {_short(new)}'


def explain_difference(old_parts, new_parts, inputs=None):
    '''which component of a key changed, for `why`. returns a list of
    short phrases, not a diff, because the useful answer is "param j1
    changed" rather than forty lines of json. `inputs` are the task's
    input paths in key order, so a moved input is named with both
    digests (PLAN sect. 6.4; review 2026-09-25, 2.8) rather than
    reported as "an input changed".

    a pipeline task carries lists where a plain task carries one tool
    and one params dict; its phrases name the stage, because "stage 2
    (window): param j1 changed" is the answer and "params changed"
    is not.'''
    out = []
    if old_parts.get('engine_version') != new_parts.get('engine_version'):
        out.append('engine_version changed')
    if old_parts.get('env') != new_parts.get('env'):
        out.append('env changed')

    old_t = old_parts.get('tool')
    new_t = new_parts.get('tool')
    old_p = old_parts.get('params', {})
    new_p = new_parts.get('params', {})

    if isinstance(old_p, list) or isinstance(new_p, list):
        same_shape = (isinstance(old_p, list) and isinstance(new_p, list)
                      and isinstance(old_t, list) and isinstance(new_t, list)
                      and len(old_p) == len(new_p)
                      and len(old_t) == len(new_t))
        if not same_shape:
            out.append('the pipeline changed shape')
        else:
            for i, (ot, nt) in enumerate(zip(old_t, new_t)):
                if ot != nt:
                    out.append(f'{_stage_label(nt, i)}: tool changed')
            for i, (op, np) in enumerate(zip(old_p, new_p)):
                label = _stage_label(new_t[i], i)
                out.extend(f'{label}: {d}' for d in _param_diff(op, np))
    else:
        if old_t != new_t:
            out.append('tool changed')
        out.extend(_param_diff(old_p, new_p))

    old_i = old_parts.get('inputs') or []
    new_i = new_parts.get('inputs') or []
    if old_i != new_i:
        named = inputs is not None and len(inputs) == len(new_i)
        if len(old_i) != len(new_i) or not named:
            out.append('the input list changed')
        else:
            out.extend(f'input {p} changed ({_moved(o, n)})'
                       for p, o, n in zip(inputs, old_i, new_i) if o != n)
    return out

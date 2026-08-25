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


def explain_difference(old_parts, new_parts):
    '''which component of a key changed, for `why`. returns a list of
    short phrases, not a diff, because the useful answer is "param j1
    changed" rather than forty lines of json.'''
    out = []
    for name in ('engine_version', 'tool', 'env'):
        if old_parts.get(name) != new_parts.get(name):
            out.append(f'{name} changed')
    old_p = old_parts.get('params', {})
    new_p = new_parts.get('params', {})
    for k in sorted(set(old_p) | set(new_p)):
        if old_p.get(k) != new_p.get(k):
            if k not in new_p:
                out.append(f'param {k} removed (was {old_p[k]!r})')
            elif k not in old_p:
                out.append(f'param {k} added ({new_p[k]!r})')
            else:
                out.append(f'param {k} changed ({old_p[k]!r} -> {new_p[k]!r})')
    if old_parts.get('inputs') != new_parts.get('inputs'):
        out.append('an input changed')
    return out

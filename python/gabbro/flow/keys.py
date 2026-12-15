# the task key.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, August 2026.
# Updated December 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
'''
the task key.

    key = H( tool_identity || canonical_params || input_digests
             || env_subset || engine_version || output )

PLAN.md sect. 6.4. All five components are here from the first commit,
because the throwaway spike had four and the missing ones showed up as
four failures in the Phase 3 perturbation suite before any of this was
written. See tests/flow/scenarios.py, which is the specification. The
sixth, the output path, joined on 2026-09-26 (review 2026-09-25, 2.6):
two tasks with one computation and two outputs are two tasks.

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
  output           the path the task writes, so two tasks with the
                   same computation and different outputs (a duplicate
                   element in f.map) never share a record
'''
import dataclasses
import hashlib
import inspect
import json
import os
import re
import sys

## raise only when the meaning of a key changes, since every cached
## result in existence stops matching. 2: the output path joined the
## key (2026-09-26), so a record made under 1 misses cleanly. 3: a
## tool of the core is keyed by its build hash, what it is built from,
## not by the digest of the whole gb binary (#240, ADR 0076). 4: an
## action's identity folds the values of a class body and of a module
## taken whole as they are, beside their text (#424).
ENGINE_VERSION = '4'
'''the version of what a task key means, part of every key: a record
made under another version misses cleanly.'''


class Unfoldable(ValueError):
    '''a value the key cannot fold: one whose identity is its address,
    which no other process shares, or code met where the caller
    expects a value. the message names the value and where it sat.'''


## an address in a repr: the object's identity is where it sits in
## memory, and a key built on it differs in every process
_ADDR = re.compile(r' at 0x[0-9a-fA-F]+')


def canonical(value, code=None, label='value', place=None):
    '''one value in the form the key folds it: json-clean, the same in
    every process, and blind to nothing the action can read (review
    2026-09-26, 1.1 and 1.2).

    a plain value passes through; a tuple is a list; a dict with
    string keys keeps them, sorted; a set, and a dict with any other
    key, is sorted by the repr of its folded members under a tag;
    bytes are hex; an ndarray is its dtype, shape, and the digest of
    its bytes (numpy is never imported here, only recognized once
    the flow has); a dataclass instance is its fields; a module its
    name; an object with a custom repr its repr; an object with the
    default repr its class and its state (__dict__ or __slots__).
    code is what to make of a function, class, method, or callable
    instance met inside a value, which is code and not a value: it
    returns a stand-in (the graph names it here and walks it), and
    without it such a value is refused. what is left, a repr that
    carries an address, is refused with Unfoldable naming it: a
    refusal the user reads beats a key that differs per process.
    place is what to make of a path, a string or an os.PathLike met
    anywhere in the value: a stand-in, or None to fold it as it is
    (the graph names a path inside the flow's tree relatively, so a
    checkout that moves keys the same).

    Args:
        value   the parameter or constant
        code    callable(obj) -> stand-in for code met inside the
                value; None refuses it
        label   where the value sits, for the refusal
        place   callable(path) -> stand-in or None; None folds every
                path as it is

    Returns:
        the json-clean form
    '''
    return _fold(value, code, label, (), place)


def _fold(v, code, label, path, place=None):
    if place is not None and isinstance(v, (str, os.PathLike)):
        stand = place(v)
        if stand is not None:
            return stand
    if v is None or isinstance(v, (bool, int, float, str)):
        return v
    if isinstance(v, (bytes, bytearray)):
        return {'__bytes__': bytes(v).hex()}
    if isinstance(v, complex):
        return {'__complex__': [v.real, v.imag]}
    if id(v) in path:
        raise Unfoldable(f'{label}: {_name(v)} refers to itself')
    path = path + (id(v),)
    if isinstance(v, (list, tuple)):
        return [_fold(x, code, f'{label}[{i}]', path, place)
                for i, x in enumerate(v)]
    if isinstance(v, dict):
        if all(isinstance(k, str) for k in v):
            return {k: _fold(v[k], code, f'{label}[{k!r}]', path, place)
                    for k in sorted(v)}
        pairs = [[_fold(k, code, f'{label} key {k!r}', path, place),
                  _fold(x, code, f'{label}[{k!r}]', path, place)]
                 for k, x in v.items()]
        return {'__dict__': sorted(pairs, key=repr)}
    if isinstance(v, (set, frozenset)):
        return {'__set__': sorted((_fold(x, code, label, path, place)
                                   for x in v), key=repr)}
    np = sys.modules.get('numpy')
    if np is not None and isinstance(v, np.generic):
        return _fold(v.item(), code, label, path, place)
    if np is not None and isinstance(v, np.ndarray):
        if v.dtype.hasobject:
            return {'__ndarray__': {'dtype': 'object', 'shape': list(v.shape),
                                    'items': _fold(v.tolist(), code, label,
                                                   path, place)}}
        h = hashlib.blake2b(v.tobytes(), digest_size=16)
        return {'__ndarray__': {'dtype': v.dtype.str, 'shape': list(v.shape),
                                'digest': h.hexdigest()}}
    if dataclasses.is_dataclass(v) and not isinstance(v, type):
        out = {'__dataclass__': _name(type(v)),
               'fields': {f.name: _fold(getattr(v, f.name), code,
                                        f'{label}.{f.name}', path, place)
                          for f in sorted(dataclasses.fields(v),
                                          key=lambda f: f.name)}}
        if code is not None:
            out['class'] = code(type(v))
        return out
    if inspect.ismodule(v):
        return {'__module__': v.__name__}
    if callable(v):
        if code is None:
            raise Unfoldable(f'{label}: {_name(v)} is code, not a value')
        return code(v)
    try:
        r = repr(v)
    except Exception as exc:                                  # noqa: BLE001
        raise Unfoldable(f'{label}: {_name(v)} has no repr '
                         f'({type(exc).__name__})') from None
    if type(v).__repr__ is not object.__repr__ and not _ADDR.search(r):
        return {'__repr__': r}
    state = _state(v)
    if state is None:
        raise Unfoldable(
            f'{label}: {r[:80]} cannot be folded into a task key; give it '
            f'a repr without an address, make it a dataclass, or keep its '
            f'state in plain attributes')
    out = {'__object__': _name(type(v)),
           'state': _fold(state, code, label, path, place)}
    if code is not None:
        out['class'] = code(type(v))
    return out


def _state(v):
    '''an object's own attributes, or None when it keeps none.'''
    d = getattr(v, '__dict__', None)
    if isinstance(d, dict):
        return dict(d)
    out = {}
    for cls in type(v).__mro__:
        slots = getattr(cls, '__slots__', ())
        for s in ((slots,) if isinstance(slots, str) else slots):
            if hasattr(v, s):
                out[s] = getattr(v, s)
    return out or None


def _name(obj):
    '''module.qualname of code or a class, the type's for anything else.'''
    if not (inspect.isroutine(obj) or inspect.isclass(obj)):
        obj = type(obj)
    return f'{getattr(obj, "__module__", "?")}.' \
           f'{getattr(obj, "__qualname__", getattr(obj, "__name__", "?"))}'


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
    '''the part of the environment a task is allowed to notice. a
    variable whose name says it holds a secret (_SECRET) is kept as a
    digest of its value (review 2026-10-08): a change to it still
    moves the key, and the value never reaches cache.db or a sidecar.'''
    out = {}
    for k in sorted(allowlist or ()):
        if k not in env:
            continue
        v = env[k]
        if _SECRET.search(k):
            d = hashlib.blake2b(str(v).encode(), digest_size=16).hexdigest()
            v = f'blake2b-{d}'
        out[k] = v
    return out


def tool_identity(tool_id, binary_hash):
    '''name and version, plus what the tool is built from (its build
    hash) or, for a tool that reports none, what its binary contains.

    the hash is what catches a tool rebuilt in place without its version
    being touched, which is the ordinary case during development and the
    one a version string silently gets wrong.
    '''
    return {'id': tool_id, 'binary': binary_hash}


def key_of_parts(parts):
    '''sorted-key json so that ordering is never part of the key. the
    parts are json-clean by construction (canonical folds every
    value), so nothing falls back to str, whose text may carry an
    address.'''
    blob = json.dumps(parts, sort_keys=True, separators=(',', ':')).encode()
    return hashlib.blake2b(blob, digest_size=16).hexdigest()


def compute(tool_id, binary_hash, params, defaults, input_digests,
            allowlist, env, engine_version=ENGINE_VERSION, output=None):
    return key_of_parts({
        'engine_version': engine_version,
        'tool':           tool_identity(tool_id, binary_hash),
        'params':         canonical(canonical_params(params, defaults)),
        'inputs':         list(input_digests),
        'env':            env_subset(allowlist, env),
        'output':         output,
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


## a variable whose name says it holds a secret: `why` names it and
## never prints its value
_SECRET = re.compile(r'SECRET|TOKEN|PASSW|KEY|CRED|AUTH|PRIVATE|COOKIE', re.I)


def _env_diff(old_e, new_e):
    '''one phrase per allowlisted variable that moved, by name, with
    its old and new values unless the name says it holds a secret.'''
    out = []
    for k in sorted(set(old_e) | set(new_e)):
        o, n = old_e.get(k), new_e.get(k)
        if o == n:
            continue
        hide = _SECRET.search(k) is not None
        if k not in new_e:
            what, vals = 'unset', f' (was {_fmt(o)})'
        elif k not in old_e:
            what, vals = 'set', f' ({_fmt(n)})'
        else:
            what, vals = 'changed', f' ({_fmt(o)} -> {_fmt(n)})'
        out.append(f'env {k} {what}' + ('' if hide else vals))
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


def _code_diff(old_t, new_t, old_s, new_s):
    '''what of a python action's code changed (issue #292): the files
    and functions whose digests moved, where both the record and the
    task now carry them; that the code changed, where the record
    predates them; None for a task that is not backed by an action.'''
    if not (isinstance(old_t, dict) and isinstance(new_t, dict)):
        return None
    if old_t.get('id') != new_t.get('id') or not all(
            str(t.get('binary') or '').startswith('py-')
            for t in (old_t, new_t)):
        return None
    what = "the action's code changed"
    if not (isinstance(old_s, dict) and isinstance(new_s, dict)):
        return what
    moved = sorted(k for k in old_s.keys() | new_s.keys()
                   if old_s.get(k) != new_s.get(k))
    return f'{what}: {", ".join(moved)}' if moved else what


def explain_difference(old_parts, new_parts, inputs=None, sources=None):
    '''which component of a key changed, for `why`. returns a list of
    short phrases, not a diff, because the useful answer is "param j1
    changed" rather than forty lines of json; an allowlisted variable
    is named, with its values unless its name says it holds a secret.
    `inputs` are the task's
    input paths in key order, so a moved input is named with both
    digests (PLAN sect. 6.4; review 2026-09-25, 2.8) rather than
    reported as "an input changed".

    a pipeline task carries lists where a plain task carries one tool
    and one params dict; its phrases name the stage, because "stage 2
    (window): param j1 changed" is the answer and "params changed"
    is not. `sources` are the digests per function and class of an
    action-backed task's code now, which the record keeps beside its
    parts, so the code that moved is named (issue #292).'''
    out = []
    if old_parts.get('engine_version') != new_parts.get('engine_version'):
        out.append('engine_version changed')
    old_e = old_parts.get('env')
    new_e = new_parts.get('env')
    if old_e != new_e:
        ## each variable by name, a secret's value never printed (the
        ## tutorial writers' rough edge 11)
        both = isinstance(old_e, dict) and isinstance(new_e, dict)
        out.extend((_env_diff(old_e, new_e) if both else [])
                   or ['env changed'])
    if old_parts.get('output') != new_parts.get('output'):
        out.append('the output path changed')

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
            out.append(_code_diff(old_t, new_t, old_parts.get('sources'),
                                  sources) or 'tool changed')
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

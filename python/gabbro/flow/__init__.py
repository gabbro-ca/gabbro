# the flow engine: a DAG, a content-addressed cache, and an explanation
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
the flow engine: a DAG, a content-addressed cache, and an explanation
of why anything is about to run.

PLAN.md sect. 6, ADR 0008. Standard library only, by design: this
project exists because a dependency graph rather than a file format
forced another project's licence, and the engine is small enough to
own.

    from gabbro.flow import Flow, Task, ToolInfo

    f = Flow(workdir='.flow', allowlist=[], env=os.environ)
    f.tool(ToolInfo(name='window', tool_id='window@0.1',
                    binary='/usr/local/bin/gbwindow',
                    defaults={'squeeze': True}))
    f.add(Task(name='w0', tool='window', inputs=['a.rsf'],
               output='b.rsf', params={'n1': 400}, action=run_window))

    f.plan()          # what would run, and why
    f.why('w0')       # the causal chain for one target
    f.run()           # bring everything up to date

The specification is tests/flow/scenarios.py, which was written before
any of this and which decides what each of the five key components has
to mean.
'''
from .cache import Cache
from .graph import ALL_CPUS, Flow, FlowError, Resources, Task, ToolInfo
from .keys import ENGINE_VERSION
from .proc import (DispatchExecutor, ProcError, ProcExecutor, describe,
                   find_tool, local_budget, node_cpus, resolve)

__all__ = ['ALL_CPUS', 'Cache', 'Flow', 'FlowError', 'Resources', 'Task',
           'ToolInfo', 'ENGINE_VERSION', 'ProcError',
           'ProcExecutor', 'DispatchExecutor', 'describe', 'find_tool',
           'local_budget', 'node_cpus', 'resolve']

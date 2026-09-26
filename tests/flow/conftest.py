# pytest collects nothing here by design; this says so instead of reporting an empty green run.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, September 2026.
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

# pytest collects nothing here by design; this says so instead of reporting an empty green run.
'''
pytest collects nothing here by design; this says so instead of
reporting an empty green run.

The flow suites are stdlib runners (tests/flow/README.md): each
prints a summary and exits nonzero on a failure, and `make check`
runs them all. `pytest tests/flow` would otherwise exit 5 with "no
tests ran", which a pytest-driven ci could read as success; every
runner here is reported skipped with the reason instead. Without
pytest installed this file is inert, since the runners need nothing.
'''
try:
    import pytest
except ImportError:
    pytest = None

if pytest is not None:
    class Runner(pytest.Module):
        '''a runner file: skipped at collection, with the reason.'''

        def collect(self):
            pytest.skip('these suites are runners; see tests/flow/README.md')

    def pytest_pycollect_makemodule(module_path, parent):
        return Runner.from_parent(parent, path=module_path)

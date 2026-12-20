#!/usr/bin/env bash
set -euo pipefail

# Only a trusted archive and explicitly approved disposable local DB.
# Never use this wrapper on a production host, tunnel, or remote cluster.
# See docs/operations/iw18-batch-d.md for the fresh target/role requirements.
cd "$(dirname "${BASH_SOURCE[0]}")/.."
exec python -m apps.internal_ops.iw18_restore_guard

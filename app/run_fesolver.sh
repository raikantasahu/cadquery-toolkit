#!/usr/bin/env bash
# Run the fesolver CLI in the "fesolver" conda env, passing all arguments
# through. The site binding for the FESolver descriptor points here.
set -euo pipefail

eval "$(conda shell.bash hook 2>/dev/null)"
conda activate fesolver

fesolver "$@"

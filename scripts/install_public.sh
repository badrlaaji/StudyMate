#!/bin/sh
# Install command of the public API on Vercel: its bundle must stay under 225 MB.
set -e
# The list is complete and pinned; --no-deps keeps out what it leaves aside on purpose.
uv pip install --no-deps -r requirements-public.txt
# Second copy of the ONNX engine (35 MB), for C programs: Python uses the other one.
folder=$(python -c "import sysconfig; print(sysconfig.get_path('platlib'))")
rm -f "$folder"/onnxruntime/capi/libonnxruntime.so.*

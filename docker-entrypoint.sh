#!/bin/sh
set -e

# Apply migrations, then hand off to granian as PID 1 (exec: signals reach the server).
# One worker: the job loop (feeds, downloads) runs inside the app and must run once.
# A request cut off by the shutdown can leave a thread that would keep the worker from exiting.
podpod migrate
exec granian --interface asgi --factory --host 0.0.0.0 --port 8000 --workers 1 --workers-kill-timeout 5 podpod.main:create_app

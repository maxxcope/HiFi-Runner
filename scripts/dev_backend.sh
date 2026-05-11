set -euo pipefail

echo "Cleaning up old processes and cache..."
pkill -9 -f "python -m backend" || true
find . -name "__pycache__" -type d -exec rm -rf {} +

export HIFIRUNNER_HOME="/data1/HiFiRunner_home"
export HIFIRUNNER_HOME_WARNING="1"
echo "Starting backend with HIFIRUNNER_HOME=${HIFIRUNNER_HOME}"

exec ~/.local/bin/micromamba run -p ~/.micromamba/envs/hifirunner \
  uvicorn backend.app.main:app --host 127.0.0.1 --port 8787 --reload --reload-dir backend
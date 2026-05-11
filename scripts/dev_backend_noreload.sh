set -euo pipefail

export HIFIRUNNER_HOME="/data1/HiFiRunner_home"
export HIFIRUNNER_HOME_WARNING="1"
echo "Starting backend with HIFIRUNNER_HOME=${HIFIRUNNER_HOME}"

exec ~/.local/bin/micromamba run -p ~/.micromamba/envs/hifirunner \
  uvicorn backend.app.main:app --host 127.0.0.1 --port 8787

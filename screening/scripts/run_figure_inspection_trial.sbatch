#!/bin/bash
# Phase-1 check of visual figure inspection: run the figure_inspector model (qwen3.8) on every
# figure cited by an inspect_figure recovery task whose paper has a retained PDF. Read-only over
# the run; writes outputs/figure_trial-<jobid>.json.
#
#   sbatch screening/scripts/run_figure_inspection_trial.sbatch        # RUN_NAME=opkc_all

#SBATCH --job-name=figure-trial
#SBATCH --account=ucb535_asc4
#SBATCH --partition=aa100
#SBATCH --qos=gpu-normal
#SBATCH --gres=gpu:a100-40gb:1
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=8
#SBATCH --mem=32G
#SBATCH --time=01:30:00
#SBATCH --output=/scratch/alpine/fana6609/ai-agents/LivingKB/outputs/slurm-%x-%j.out

set -euo pipefail
REPO=/scratch/alpine/fana6609/ai-agents/LivingKB
RUN="$REPO/screening/outputs/desk/${RUN_NAME:-opkc_all}"
export OLLAMA_MODELS=/scratch/alpine/fana6609/ollama/models
set +u; module purge; module load ollama; set -u
export OLLAMA_FLASH_ATTENTION=1
export OLLAMA_HOST=127.0.0.1:$((20000 + SLURM_JOB_ID % 20000))
mkdir -p "$OLLAMA_TMPDIR"
ollama serve >"$REPO/outputs/ollama-figure-trial-$SLURM_JOB_ID.log" 2>&1 &
OLLAMA_PID=$!
trap 'kill $OLLAMA_PID 2>/dev/null || true' EXIT
for i in $(seq 60); do ollama list >/dev/null 2>&1 && break; sleep 2; done
ollama show qwen3.8:latest >/dev/null || { echo "qwen3.8:latest missing"; exit 1; }
nvidia-smi --query-gpu=name,memory.total --format=csv,noheader
cd "$REPO"
.venv/bin/python screening/scripts/figure_inspection_trial.py "$OLLAMA_HOST" \
    "$REPO/outputs/figure_trial-$SLURM_JOB_ID.json" "$RUN"

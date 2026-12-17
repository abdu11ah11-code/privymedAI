# Optional GPU environment for batch jobs (PKLI plan, Phase 1). Run once, online, from the
# repository root:   powershell -ExecutionPolicy Bypass -File scripts\setup_gpu_env.ps1
#
# Why a separate environment: onnxruntime (CPU) and onnxruntime-gpu install the same Python
# module, so they cannot share the project's .venv. The default install (.venv, uv sync) stays
# CPU-only and unchanged; the web app never uses the GPU.
#
# onnxruntime-gpu 1.32.0 needs the CUDA 13 runtime and cuDNN 9; the [cuda,cudnn] extras bring
# them as NVIDIA wheels (a large download), so no system CUDA install is needed. Needs an NVIDIA
# driver that supports CUDA 13 (on the owner's laptop: 591.62).
#
# Then:  .venv-gpu\Scripts\privymed-batch --device cuda --input ... --output ...

$ErrorActionPreference = 'Stop'
$env:Path = [Environment]::GetEnvironmentVariable('Path','Machine') + ';' + [Environment]::GetEnvironmentVariable('Path','User')
$py = '.venv-gpu\Scripts\python.exe'
uv venv --python 3.12 .venv-gpu
# Same versions as the project's lock for the packages the detector uses.
uv pip install --python $py -e . 'onnxruntime-gpu[cuda,cudnn]==1.32.0' 'tokenizers==0.23.3' 'numpy==2.5.5' psutil
& $py -c "import onnxruntime as o; o.preload_dlls(); print('providers:', o.get_available_providers())"

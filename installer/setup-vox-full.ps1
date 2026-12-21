# Optional Windows CUDA service. Run from a CueToCut checkout with uv installed.
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$Root,
    [switch]$CheckOnly
)
$ErrorActionPreference = 'Stop'
$Root = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Root)
if ($Root -notmatch '^[A-Za-z]:\\.+') { throw 'Choose a dedicated folder on a local drive.' }
$py = Join-Path $Root 'env\Scripts\python.exe'
$repo = Split-Path $PSScriptRoot -Parent
function Invoke-VoiceSetupStep {
    param([string[]]$Arguments)
    & uv @Arguments
    if ($LASTEXITCODE) { throw 'Could not prepare the local Python environment.' }
}
if (-not $CheckOnly) {
    $drive = [IO.DriveInfo]::new([IO.Path]::GetPathRoot($Root))
    if ($drive.AvailableFreeSpace -lt 24GB) { throw 'The service needs 24 GiB free during installation.' }
    $marker = Join-Path $Root '.cuetocut-vox'
    if ((Test-Path -LiteralPath $Root) -and !(Test-Path -LiteralPath $marker) -and
        (Get-ChildItem -LiteralPath $Root -Force)) { throw 'Choose an empty service directory.' }
    New-Item -ItemType Directory -Force -Path $Root,(Join-Path $Root 'tmp') | Out-Null
    Set-Content -LiteralPath $marker -Value 'VoxCPM2 2.0.3'
    $env:TEMP = Join-Path $Root 'tmp'
    $env:TMP = $env:TEMP
    $env:UV_CACHE_DIR = Join-Path $Root 'cache'
    $env:UV_PYTHON_INSTALL_DIR = Join-Path $Root 'python'
    if (!(Test-Path -LiteralPath $py)) {
        Invoke-VoiceSetupStep @('venv','--python','3.11',(Join-Path $Root 'env'))
    }
    Invoke-VoiceSetupStep @('pip','install','--python',$py,'--no-deps','voxcpm==2.0.3')
    Invoke-VoiceSetupStep @('pip','install','--python',$py,'--index','https://download.pytorch.org/whl/cu128',
        'torch==2.8.0+cu128','torchaudio==2.8.0+cu128')
    Invoke-VoiceSetupStep @('pip','install','--python',$py,'transformers==4.57.6','faster-whisper==1.2.1',
        'numpy==2.2.6','librosa==0.11.0','pydantic>=2,<3','einops','soundfile','safetensors','tqdm','sentencepiece','protobuf')
    $models = @(
        @('openbmb/VoxCPM2','7936080b41163874f38610f46f438e2c0757f9fd','VoxCPM2',
          @('config.json','model.safetensors','audiovae.pth','special_tokens_map.json','tokenizer.json','tokenizer_config.json')),
        @('Systran/faster-whisper-small','536b0662742c02347bc0e980a01041f333bce120','faster-whisper-small',
          @('config.json','model.bin','tokenizer.json','vocabulary.txt')),
        @('Wespeaker/wespeaker-voxceleb-resnet34-LM','f0c48c298fd835726c27956a5d617bad7115627e','.',
          @('voxceleb_resnet34_LM.onnx'))
    )
    foreach ($entry in $models) {
        $target = Join-Path $Root $entry[2]
        New-Item -ItemType Directory -Force -Path $target | Out-Null
        foreach ($name in $entry[3]) {
            $file = Join-Path $target $name
            if (Test-Path -LiteralPath $file) { continue }
            & curl.exe -fsSL --retry 3 -C - "https://huggingface.co/$($entry[0])/resolve/$($entry[1])/$name" -o "$file.part"
            if ($LASTEXITCODE) { throw "Could not download $name" }
            Move-Item -LiteralPath "$file.part" -Destination $file
        }
    }
}
Push-Location $repo
try {
    & python -B -c 'from cuetocut.engine.vox_assets import service_ready; import sys; sys.exit(0 if service_ready(sys.argv[1],verify=True) else 1)' $Root
    if ($LASTEXITCODE) { throw 'Incomplete or invalid service assets.' }
    & $py -I -B -c 'import torch, voxcpm, faster_whisper, soundfile, librosa; assert torch.cuda.is_bf16_supported()'
    if ($LASTEXITCODE) { throw 'Check CUDA, GPU and service packages.' }
    Write-Output "CueToCut VoxCPM2 ready in $Root"
} finally { Pop-Location }

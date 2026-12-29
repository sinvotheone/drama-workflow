$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$build = Join-Path $root '.build'
$version = '3.12.10'
$archive = Join-Path $build "python-$version-embed-amd64.zip"
$runtime = Join-Path $build 'python'
$python = Join-Path $root '.venv/Scripts/python.exe'

if (!(Test-Path -LiteralPath $python -PathType Leaf)) {
    throw 'Create the project .venv with Python 3.12 x64 before packaging.'
}
& $python -c 'import sys; assert sys.version_info[:2] == (3, 12) and sys.maxsize > 2**32'
if ($LASTEXITCODE -ne 0) { throw 'The project environment must use Python 3.12 x64.' }

New-Item -ItemType Directory -Path $build -Force | Out-Null
if (!(Test-Path -LiteralPath $archive -PathType Leaf)) {
    $download = "$archive.download"
    Invoke-WebRequest -UseBasicParsing "https://www.python.org/ftp/python/$version/python-$version-embed-amd64.zip" -OutFile $download
    Move-Item -LiteralPath $download -Destination $archive -Force
}
$staging = Join-Path $build ('python-' + [guid]::NewGuid().ToString('N'))
Expand-Archive -LiteralPath $archive -DestinationPath $staging
$dependencies = Join-Path $staging 'Lib/site-packages'
& $python -m pip install --disable-pip-version-check --prefer-binary --no-compile --target $dependencies -r (Join-Path $root 'requirements.txt')
if ($LASTEXITCODE -ne 0) { throw 'Failed to install the bundled Python dependencies.' }
@('python312.zip', '.', '..', 'Lib/site-packages', '') |
    Set-Content -LiteralPath (Join-Path $staging 'python312._pth') -Encoding ascii
& (Join-Path $staging 'python.exe') -c 'import av, fastapi, httpx, PIL, sqlite3, tos, uvicorn'
if ($LASTEXITCODE -ne 0) { throw 'Bundled Python failed its dependency check.' }

if (Test-Path -LiteralPath $runtime) {
    $expected = Join-Path (Resolve-Path -LiteralPath $build).Path 'python'
    $actual = Get-Item -LiteralPath $runtime
    if ($actual.FullName -ne $expected -or ($actual.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw 'Unexpected Python build output path.'
    }
    Remove-Item -LiteralPath $actual.FullName -Recurse -Force
}
Move-Item -LiteralPath $staging -Destination $runtime

param(
    [string] $OutputDirectory = (Join-Path $PSScriptRoot 'dist'),
    [string] $PythonExecutable
)

$ErrorActionPreference = 'Stop'
if ($env:PROCESSOR_ARCHITECTURE -ne 'AMD64') {
    throw 'Build the Windows x64 zip on 64-bit Windows.'
}
$pythonVersion = '3.14.10'
if (-not $PythonExecutable) {
    $PythonExecutable = uv python find $pythonVersion
    if ($LASTEXITCODE -ne 0) { throw "Install Python $pythonVersion or pass -PythonExecutable." }
}
$runtime = & $PythonExecutable -c 'import platform; print(platform.python_version())'
if ($LASTEXITCODE -ne 0 -or $runtime -ne $pythonVersion) {
    throw "The release requires Python $pythonVersion."
}

$archive = Join-Path $OutputDirectory 'llm-bench-windows-x64.zip'
if (Test-Path -LiteralPath $archive) {
    throw "Archive already exists. Choose a different output directory: $archive"
}

$tempRoot = [IO.Path]::GetFullPath([IO.Path]::GetTempPath())
$scratch = Join-Path $tempRoot ('llm-bench-build-' + [guid]::NewGuid())
New-Item -ItemType Directory -Path $scratch | Out-Null
try {
    $dist = Join-Path $scratch 'dist'
    uv run --isolated --no-project --python $PythonExecutable --with 'pyinstaller==6.22.3' `
        pyinstaller --name 'LLM Bench' --onedir --console `
        --distpath $dist --workpath (Join-Path $scratch 'work') --specpath $scratch `
        --add-data "$(Join-Path $PSScriptRoot 'web'):web" `
        (Join-Path $PSScriptRoot 'bench_web.py')
    if ($LASTEXITCODE -ne 0) { throw 'PyInstaller failed.' }

    $bundle = Join-Path $dist 'LLM Bench'
    Copy-Item -LiteralPath (Join-Path (Split-Path $PythonExecutable) 'LICENSE.txt') `
        -Destination (Join-Path $bundle 'PYTHON-LICENSE.txt')
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'README.md'),
        (Join-Path $PSScriptRoot 'BENCHMARK-GUIDE.md'),
        (Join-Path $PSScriptRoot 'SECURITY.md'),
        (Join-Path $PSScriptRoot 'WINDOWS-BETA.md') -Destination $bundle
    New-Item -ItemType Directory -Path $OutputDirectory -Force | Out-Null
    Compress-Archive -LiteralPath $bundle -DestinationPath $archive
    $hash = Get-FileHash -LiteralPath $archive -Algorithm SHA256
    $checksum = "$($hash.Hash.ToLowerInvariant())  $(Split-Path $archive -Leaf)"
    Set-Content -LiteralPath "${archive}.sha256" -Value $checksum -Encoding ascii
    $hash
} finally {
    $resolved = (Resolve-Path -LiteralPath $scratch).Path
    if ((Split-Path $resolved) -eq $tempRoot.TrimEnd('\') `
            -and (Split-Path $resolved -Leaf) -match '^llm-bench-build-[a-f0-9-]{36}$') {
        Remove-Item -LiteralPath $resolved -Recurse -Force
    }
}

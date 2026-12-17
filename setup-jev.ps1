# Optional Windows CPU build. Requires curl.exe, tar.exe, Ninja, CMake and MinGW-w64 on PATH.
param([string]$Directory = "$PSScriptRoot/.stress/jev-gguf")
$ErrorActionPreference = "Stop"
$revision = "0afb4d7b29dbcffd0ca7d3b6c37fac56430b0b99"
$release = "https://huggingface.co/chaoliangUNSW/Jev-Style-0.8B-Decision-v3-GGUF/resolve/$revision"
$commit = "441df11f65ea0b6d0c72965aaf70c8241070ddcb"
$llama = "$Directory/llama.cpp-$commit"
$build = "$llama/build"
New-Item -ItemType Directory -Force -Path "$Directory/tokenizer", "$Directory/build" | Out-Null

function Get-VerifiedArtifact($Url, $Name, $Digest) {
    $file = Join-Path $Directory $Name
    if (!(Test-Path -LiteralPath $file)) {
        curl.exe -fsSL --retry 2 $Url -o $file
        if ($LASTEXITCODE) { throw "Download failed for $Name" }
    }
    if ((Get-FileHash -LiteralPath $file).Hash -ne $Digest) { throw "Checksum mismatch for $Name" }
}

Get-VerifiedArtifact "$release/manifest.json" "manifest.json" "9d541bbf651e60dfbed11bc7e1c8b223737237b650a4b64272561b367c763411"
$manifest = Get-Content -Raw -LiteralPath "$Directory/manifest.json" | ConvertFrom-Json
foreach ($name in @("LICENSE", "NOTICE", "jev_score.cpp", "jev_style_decision_gguf.py",
        "readout_config.json", "tokenizer/tokenizer.json", "tokenizer/tokenizer_config.json",
        "Jev-Style-0.8B-Decision-v3-Q4_K_M.gguf")) {
    Get-VerifiedArtifact "$release/$name" $name $manifest.files.$name.sha256
}
Get-VerifiedArtifact "https://codeload.github.com/ggml-org/llama.cpp/tar.gz/$commit" "source.tgz" "d55c444401db6734c2f4bba77c4d270f0e431c9e197ce5f35da8abe19a08c91b"
tar.exe -xzf "$Directory/source.tgz" -C $Directory
if ($LASTEXITCODE) { throw "Could not extract llama.cpp" }
cmake -S $llama -B $build -G Ninja -DCMAKE_BUILD_TYPE=Release -DBUILD_SHARED_LIBS=ON `
    -DLLAMA_BUILD_TESTS=OFF -DLLAMA_BUILD_EXAMPLES=OFF -DLLAMA_BUILD_TOOLS=OFF `
    -DLLAMA_BUILD_SERVER=OFF -DLLAMA_CURL=OFF -DGGML_OPENMP=ON -DGGML_NATIVE=ON
if ($LASTEXITCODE) { throw "Configuration failed" }
cmake --build $build -j 6 --target llama
if ($LASTEXITCODE) { throw "llama.cpp build failed" }
g++ -std=c++17 -O2 -I"$llama/include" -I"$llama/ggml/include" -I"$llama/vendor" `
    "$Directory/jev_score.cpp" -o "$build/bin/jev-score.exe" -L"$build/src" -L"$build/ggml/src" `
    -lllama -lggml -lggml-base
if ($LASTEXITCODE) { throw "jev-score build failed" }
Copy-Item -Path "$build/bin/*.dll","$build/bin/jev-score.exe" -Destination "$Directory/build"

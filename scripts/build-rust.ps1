param([switch]$Check, [switch]$Dev)
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot
$originalEncodedFlags = $env:CARGO_ENCODED_RUSTFLAGS
Push-Location $root
try {
    # A checkout may use a project-local toolchain or the developer's normal Rust installation.
    if (Test-Path .tools/cargo/bin/cargo.exe) {
        $env:CARGO_HOME = Join-Path $root .tools/cargo
        $env:RUSTUP_HOME = Join-Path $root .tools/rustup
        $env:Path = "$env:CARGO_HOME\bin;$env:Path"
    }
    $sdk = Join-Path $root '.tools/winsdk'
    if (Test-Path "$sdk/crt/lib/x86_64/libcmt.lib") {
        $env:RUSTUP_TOOLCHAIN = 'stable-x86_64-pc-windows-msvc'
        $llvm = (Resolve-Path '.tools/llvm-mingw-*/bin' | Select-Object -First 1).Path
        $env:CARGO_TARGET_X86_64_PC_WINDOWS_MSVC_LINKER = (Resolve-Path '.tools/rustup/toolchains/stable-x86_64-pc-windows-msvc/lib/rustlib/x86_64-pc-windows-msvc/bin/rust-lld.exe').Path
        $env:LIB = "$sdk/crt/lib/x86_64;$sdk/sdk/lib/um/x86_64;$sdk/sdk/lib/ucrt/x86_64"
        $env:INCLUDE = "$sdk/crt/include;$sdk/sdk/include/um;$sdk/sdk/include/shared;$sdk/sdk/include/ucrt;$sdk/sdk/include/winrt"
        $env:CC = Join-Path $llvm 'clang-cl.exe'
        $env:CXX = $env:CC
        $env:AR = Join-Path $llvm 'llvm-lib.exe'
        $env:CFLAGS = '--target=x86_64-pc-windows-msvc'
        $env:CXXFLAGS = $env:CFLAGS
        $env:RC = Join-Path $llvm 'llvm-rc.exe'
        $env:Path = "$llvm;$env:Path"
    }
    if ($Dev) { npm.cmd run tauri dev }
    elseif ($Check) { cargo check --locked --manifest-path src-tauri/Cargo.toml }
    else {
        # Filenames in Rust diagnostics are embedded in release binaries even after stripping.
        $separator = [char]31
        $flags = if ($originalEncodedFlags) { $originalEncodedFlags -split $separator }
                 elseif ($env:RUSTFLAGS) { $env:RUSTFLAGS -split '\s+' | Where-Object { $_ } }
        $roots = @($root)
        $cargoPath = if ($env:CARGO_HOME) { $env:CARGO_HOME } else { Join-Path $env:USERPROFILE '.cargo' }
        $roots += $cargoPath
        if ($env:RUSTUP_HOME) { $roots += $env:RUSTUP_HOME }
        $remaps = foreach ($path in $roots) {
            $name = if ($path -eq $root) { 'SwissPDF' } else { Split-Path $path -Leaf }
            '--remap-path-prefix'
            "$path=$name"
        }
        $env:CARGO_ENCODED_RUSTFLAGS = (@($flags | Where-Object { $_ }) + @($remaps)) -join $separator
        cargo build --release --locked --features custom-protocol --manifest-path src-tauri/Cargo.toml
    }
    exit $LASTEXITCODE
} finally {
    $env:CARGO_ENCODED_RUSTFLAGS = $originalEncodedFlags
    Pop-Location
}


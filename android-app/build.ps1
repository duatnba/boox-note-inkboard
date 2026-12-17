$ErrorActionPreference = "Stop"

$AppDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$BuildDir = Join-Path $AppDir "build"
$JavaHome = "C:\Program Files\Android\Android Studio\jbr"
$SdkDir = "$env:LOCALAPPDATA\Android\Sdk"
$BuildTools = Join-Path $SdkDir "build-tools\36.0.0"
$PlatformJar = Join-Path $SdkDir "platforms\android-36.1\android.jar"

$Javac = Join-Path $JavaHome "bin\javac.exe"
$Keytool = Join-Path $JavaHome "bin\keytool.exe"
$Aapt2 = Join-Path $BuildTools "aapt2.exe"
$D8 = Join-Path $BuildTools "d8.bat"
$ZipAlign = Join-Path $BuildTools "zipalign.exe"
$ApkSigner = Join-Path $BuildTools "apksigner.bat"

$env:JAVA_HOME = $JavaHome
$env:PATH = "$JavaHome\bin;$env:PATH"

if (Test-Path $BuildDir) { Remove-Item -Recurse -Force $BuildDir }
New-Item -ItemType Directory -Force -Path "$BuildDir\res_flat", "$BuildDir\gen", "$BuildDir\classes", "$BuildDir\dex" | Out-Null

Write-Host "[1/6] Compiling resources with aapt2..."
& $Aapt2 compile --dir "$AppDir\res" -o "$BuildDir\res_flat\resources.zip"
if ($LASTEXITCODE -ne 0) { throw "aapt2 compile failed" }

Write-Host "[2/6] Linking resources & generating R.java..."
& $Aapt2 link `
    -o "$BuildDir\unsigned-unaligned.apk" `
    -I $PlatformJar `
    --manifest "$AppDir\AndroidManifest.xml" `
    --java "$BuildDir\gen" `
    --min-sdk-version 23 `
    --target-sdk-version 28 `
    "$BuildDir\res_flat\resources.zip"
if ($LASTEXITCODE -ne 0) { throw "aapt2 link failed" }

Write-Host "[3/6] Compiling Java sources (Java 8 bytecode for Android 6 API 23)..."
$JavaFiles = @(
    Get-ChildItem -Path "$AppDir\src" -Filter "*.java" -Recurse | Select-Object -ExpandProperty FullName
    Get-ChildItem -Path "$BuildDir\gen" -Filter "*.java" -Recurse | Select-Object -ExpandProperty FullName
)
& $Javac --release 8 -encoding UTF-8 -cp $PlatformJar -d "$BuildDir\classes" @JavaFiles
if ($LASTEXITCODE -ne 0) { throw "javac failed" }

Write-Host "[4/6] Converting bytecode to DEX with d8 (--min-api 23)..."
$ClassFiles = Get-ChildItem -Path "$BuildDir\classes" -Filter "*.class" -Recurse | Select-Object -ExpandProperty FullName
& $D8 --min-api 23 --lib $PlatformJar --output "$BuildDir\dex" @ClassFiles
if ($LASTEXITCODE -ne 0) { throw "d8 failed" }

Write-Host "[5/6] Packaging classes.dex into APK & zipaligning..."
Add-Type -AssemblyName System.IO.Compression
Add-Type -AssemblyName System.IO.Compression.FileSystem
$Zip = [System.IO.Compression.ZipFile]::Open("$BuildDir\unsigned-unaligned.apk", [System.IO.Compression.ZipArchiveMode]::Update)
try {
    [System.IO.Compression.ZipFileExtensions]::CreateEntryFromFile($Zip, "$BuildDir\dex\classes.dex", "classes.dex", [System.IO.Compression.CompressionLevel]::Optimal) | Out-Null
} finally {
    $Zip.Dispose()
}

& $ZipAlign -f -p 4 "$BuildDir\unsigned-unaligned.apk" "$BuildDir\unsigned-aligned.apk"
if ($LASTEXITCODE -ne 0) { throw "zipalign failed" }

Write-Host "[6/6] Signing APK (v1 + v2 enabled for Android 6.0.1 compatibility)..."
$Keystore = Join-Path $AppDir "inkboard-debug.keystore"
if (-not (Test-Path $Keystore)) {
    & $Keytool -genkeypair -v -keystore $Keystore -storepass inkboard123 -alias inkboard -keypass inkboard123 -keyalg RSA -keysize 2048 -validity 10000 -dname "CN=BooxNoteInkBoard,O=Local,C=TW"
    if ($LASTEXITCODE -ne 0) { throw "keytool failed" }
}

$OutApk = Join-Path $BuildDir "inkboard-boox-api23.apk"
& $ApkSigner sign `
    --ks $Keystore `
    --ks-key-alias inkboard `
    --ks-pass pass:inkboard123 `
    --key-pass pass:inkboard123 `
    --v1-signing-enabled true `
    --v2-signing-enabled true `
    --out $OutApk `
    "$BuildDir\unsigned-aligned.apk"
if ($LASTEXITCODE -ne 0) { throw "apksigner failed" }

& $ApkSigner verify --verbose $OutApk
if ($LASTEXITCODE -ne 0) { throw "apksigner verify failed" }

Write-Host "BUILD SUCCESS: $OutApk"
Get-Item $OutApk | Select-Object Name, Length

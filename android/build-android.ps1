[CmdletBinding()]
param(
    [string]$BuildTools = '35.0.1',
    [string]$Platform = 'android-35',
    [string]$Version = '0.1.1',
    [int]$VersionCode = 2,
    [string]$SigningDir = (Join-Path $env:LOCALAPPDATA 'Syncow/Signing')
)
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
$jdk = Join-Path $env:JAVA_HOME 'bin'
$tools = Join-Path $env:ANDROID_HOME "build-tools/$BuildTools"
$platformJar = Join-Path $env:ANDROID_HOME "platforms/$Platform/android.jar"

function Invoke-BuildTool($Executable, $Arguments) {
    & $Executable @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Executable exited with code $LASTEXITCODE" }
}

if (!(Test-Path -LiteralPath 'zxing.jar')) { throw 'Place ZXing Core 3.5.3 at android/zxing.jar.' }

New-Item -ItemType Directory -Force generated,classes,dex,dist,dist/notices | Out-Null
Copy-Item -LiteralPath ../LICENSE -Destination dist/notices/LICENSE
Copy-Item -LiteralPath third-party/LICENSE-zxing.txt -Destination dist/notices/LICENSE-zxing.txt
Copy-Item -LiteralPath third-party/NOTICE-zxing.txt -Destination dist/notices/NOTICE-zxing.txt

Invoke-BuildTool "$tools/aapt2.exe" @('compile','--dir','res','-o','resources.zip')
Invoke-BuildTool "$tools/aapt2.exe" @('link','-I',$platformJar,'--manifest','AndroidManifest.xml','--version-code',$VersionCode,
    '--version-name',$Version,'--java','generated','-A','dist/notices','-o','unsigned.apk','resources.zip')
Invoke-BuildTool "$jdk/javac.exe" @('-encoding','UTF-8','--release','8','-classpath',"$platformJar;zxing.jar",
    '-d','classes','MainActivity.java','Receiver.java','Link.java','generated/app/syncow/lan/R.java')
Invoke-BuildTool "$jdk/jar.exe" @('cf','syncow-classes.jar','-C','classes','.')
Invoke-BuildTool "$tools/d8.bat" @('--min-api','29','--lib',$platformJar,'--output','dex','syncow-classes.jar','zxing.jar')
Invoke-BuildTool "$jdk/jar.exe" @('uf','unsigned.apk','-C','dex','classes.dex')
Invoke-BuildTool "$tools/zipalign.exe" @('-f','4','unsigned.apk','aligned.apk')

# Reuse a previous local signing key when available.
if (Test-Path -LiteralPath 'syncow-signing.p12') { $SigningDir = $PSScriptRoot }
$SigningDir = [IO.Path]::GetFullPath($SigningDir)
$keystore = Join-Path $SigningDir 'syncow-signing.p12'
$password = Join-Path $SigningDir 'signing-password.txt'
if (!(Test-Path -LiteralPath $keystore)) {
    New-Item -ItemType Directory -Force $SigningDir | Out-Null
    if (!(Test-Path -LiteralPath $password)) {
        Set-Content -LiteralPath $password -NoNewline -Encoding ascii ([Guid]::NewGuid().ToString('N'))
    }
    Invoke-BuildTool "$jdk/keytool.exe" @('-genkeypair','-keystore',$keystore,'-storetype','PKCS12',
        '-storepass:file',$password,'-alias','syncow','-keyalg','RSA','-keysize','2048','-validity','3650','-dname','CN=Syncow')
}
Invoke-BuildTool "$tools/apksigner.bat" @('sign','--ks',$keystore,'--ks-pass',"file:$password",
    '--out','dist/Syncow.apk','aligned.apk')
Invoke-BuildTool "$tools/apksigner.bat" @('verify','--verbose','--print-certs','dist/Syncow.apk')

$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
$jdk = $env:JAVA_HOME
$env:JAVA_HOME = $jdk
$tools = Join-Path $env:ANDROID_HOME 'build-tools\35.0.1'
$platform = Join-Path $env:ANDROID_HOME 'platforms\android-35\android.jar'
function Invoke-BuildTool($Executable, $Arguments) {
    & $Executable @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Executable exited with code $LASTEXITCODE" }
}
New-Item -ItemType Directory -Force generated,classes,dex | Out-Null
Invoke-BuildTool "$tools\aapt2.exe" @('compile','--dir','res','-o','resources.zip')
Invoke-BuildTool "$tools\aapt2.exe" @('link','-I',$platform,'--manifest','AndroidManifest.xml','--version-code','1','--version-name','0.1.0','--java','generated','-o','unsigned.apk','resources.zip')
Invoke-BuildTool "$jdk\bin\javac.exe" @('-encoding','UTF-8','--release','8','-classpath',"$platform;zxing.jar",'-d','classes','MainActivity.java','Receiver.java','Link.java','generated/app/syncow/lan/R.java')
Invoke-BuildTool "$jdk\bin\jar.exe" @('cf','syncow-classes.jar','-C','classes','.')
Invoke-BuildTool "$tools\d8.bat" @('--min-api','29','--lib',$platform,'--output','dex','syncow-classes.jar','zxing.jar')
Invoke-BuildTool "$jdk\bin\jar.exe" @('uf','unsigned.apk','-C','dex','classes.dex')
Invoke-BuildTool "$tools\zipalign.exe" @('-f','4','unsigned.apk','aligned.apk')
if (!(Test-Path syncow-signing.p12)) {
    $signingPassword = [Guid]::NewGuid().ToString('N')
    Set-Content -NoNewline -Encoding ascii signing-password.txt $signingPassword
    Invoke-BuildTool "$jdk\bin\keytool.exe" @('-genkeypair','-keystore','syncow-signing.p12','-storetype','PKCS12','-storepass',$signingPassword,'-alias','syncow','-keyalg','RSA','-keysize','2048','-validity','3650','-dname','CN=Syncow')
}
$signingPassword = Get-Content -Raw signing-password.txt
Invoke-BuildTool "$tools\apksigner.bat" @('sign','--ks','syncow-signing.p12','--ks-pass','file:signing-password.txt','--out','Syncow.apk','aligned.apk')
Invoke-BuildTool "$tools\apksigner.bat" @('verify','--verbose','Syncow.apk')

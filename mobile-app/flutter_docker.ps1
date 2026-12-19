<#
.SYNOPSIS
    Ejecuta comandos de Flutter dentro de Docker sin instalar Flutter SDK ni Android Studio en Windows.
.EXAMPLE
    .\mobile-app\flutter_docker.ps1 analyze
    .\mobile-app\flutter_docker.ps1 test
    .\mobile-app\flutter_docker.ps1 build apk --release
#>
param(
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$FlutterArgs
)

$ErrorActionPreference = "Stop"
$AppDir = Split-Path -Parent $MyInvocation.MyCommand.Path

docker run --rm `
    -v "${AppDir}:/app" `
    -v "phone_gamepad_pub_cache:/root/.pub-cache" `
    -v "phone_gamepad_gradle_cache:/root/.gradle" `
    -w /app `
    ghcr.io/cirruslabs/flutter:stable `
    flutter @FlutterArgs

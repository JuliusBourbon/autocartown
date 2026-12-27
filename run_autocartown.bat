@echo off
setlocal
title AutoCarTown

set "PROJECT_DIR="
set "CACHE_FILE=%LOCALAPPDATA%\autocartown_path.txt"

rem 1. Cek folder tempat file .bat ini berada (jika .bat ada di dalam project atau dipanggil via shortcut .lnk)
if exist "%~dp0main.py" if exist "%~dp0controller.py" (
    set "PROJECT_DIR=%~dp0"
    goto :FOUND
)

rem 2. Cek subfolder autocartown tepat di sebelah file .bat
if exist "%~dp0autocartown\main.py" if exist "%~dp0autocartown\controller.py" (
    set "PROJECT_DIR=%~dp0autocartown"
    goto :FOUND
)

rem 3. Cek lokasi project terakhir yang tersimpan di cache (instan)
if exist "%CACHE_FILE%" (
    set /p "CACHED_DIR="<"%CACHE_FILE%"
)
if defined CACHED_DIR (
    if exist "%CACHED_DIR%\main.py" if exist "%CACHED_DIR%\controller.py" (
        set "PROJECT_DIR=%CACHED_DIR%"
        goto :FOUND
    )
)

rem 4. Cari otomatis folder 'autocartown' di drive lokal & folder user (tanpa hardcoded path)
echo [AutoCarTown] Mencari lokasi folder project autocartown...
for /f "usebackq delims=" %%I in (`powershell -NoProfile -Command "$skip = @('Windows','Program Files','Program Files (x86)','ProgramData','AppData','$Recycle.Bin','System Volume Information','node_modules','venv','__pycache__'); $q = [System.Collections.Generic.Queue[string]]::new(); foreach ($d in [System.IO.DriveInfo]::GetDrives()) { if ($d.IsReady -and $d.DriveType -in 'Fixed','Removable' -and $d.Name -ne 'C:\') { $q.Enqueue($d.Name) } }; $q.Enqueue($env:USERPROFILE); while ($q.Count -gt 0) { $cur = $q.Dequeue(); if ((Split-Path $cur -Leaf) -ieq 'autocartown') { if ([System.IO.File]::Exists((Join-Path $cur 'main.py')) -and [System.IO.File]::Exists((Join-Path $cur 'controller.py'))) { Write-Output $cur; break } }; try { foreach ($sub in [System.IO.Directory]::EnumerateDirectories($cur)) { $name = Split-Path $sub -Leaf; if (-not $name.StartsWith('.') -and $skip -notcontains $name) { $q.Enqueue($sub) } } } catch {} }"`) do (
    set "PROJECT_DIR=%%I"
)

if not defined PROJECT_DIR (
    echo [Error] Folder project 'autocartown' tidak ditemukan!
    echo Pastikan folder bernama 'autocartown' dan berisi main.py serta controller.py.
    pause
    exit /b 1
)

:FOUND
if "%PROJECT_DIR:~-1%"=="\" set "PROJECT_DIR=%PROJECT_DIR:~0,-1%"
>"%CACHE_FILE%" echo %PROJECT_DIR%

cd /d "%PROJECT_DIR%"
python main.py
if errorlevel 1 pause

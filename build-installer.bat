@echo off
setlocal DisableDelayedExpansion
cd /d "%~dp0"
if errorlevel 1 exit /b 1

where uv >nul 2>&1
if errorlevel 1 (
    echo ERROR: uv was not found. Install it and restart this window.
    exit /b 1
)

set "ISCC="
if exist "%~dp0build\inno\ISCC.exe" set "ISCC=%~dp0build\inno\ISCC.exe"
where iscc >nul 2>&1
if not errorlevel 1 if not defined ISCC set "ISCC=iscc"
if not defined ISCC if exist "%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" set "ISCC=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"
if not defined ISCC if exist "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if not defined ISCC if exist "%ProgramFiles%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles%\Inno Setup 6\ISCC.exe"
if not defined ISCC (
    echo ERROR: Inno Setup 6 was not found.
    echo Install it with: winget install JRSoftware.InnoSetup
    echo or download it from https://jrsoftware.org/isdl.php
    exit /b 2
)

for /f %%v in ('uv run python -c "import tomllib,pathlib;print(tomllib.loads(pathlib.Path('pyproject.toml').read_text(encoding='utf-8'))['project']['version'])"') do set "VERSION=%%v"
if not defined VERSION (
    echo ERROR: could not read the version from pyproject.toml
    exit /b 1
)
echo Building RuPost %VERSION%

uv sync --group toast --group gui --group packaging || exit /b 1

uv run pyinstaller --noconfirm --onedir --windowed --name rupost-desktop --paths src ^
    --icon "src\rupost_desktop\assets\rupost.ico" ^
    --add-data "src\rupost_desktop\assets;rupost_desktop\assets" ^
    launcher.py || exit /b 1

"%ISCC%" /DAppVersion=%VERSION% installer.iss || exit /b 1

echo.
echo Installer: dist\rupost-desktop-%VERSION%-setup.exe
exit /b 0

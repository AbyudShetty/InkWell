"""Create a Windows shortcut pointing to this InkWell checkout."""

import argparse
import os
from pathlib import Path
import subprocess
import sys


def main():
    parser = argparse.ArgumentParser(description="Create the InkWell desktop shortcut.")
    parser.add_argument("--directory", type=Path, help="Save the shortcut in this folder instead of Desktop.")
    args = parser.parse_args()
    if sys.platform != "win32":
        parser.exit(1, "Shortcut setup requires Windows. Run python server.py to open InkWell.\n")

    root = Path(__file__).resolve().parent
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    if not pythonw.is_file():
        parser.exit(1, f"Could not find pythonw.exe beside {sys.executable}. Use a Windows Python installation that includes it.\n")

    env = dict(os.environ, INKWELL_ROOT=str(root), INKWELL_PYTHONW=str(pythonw))
    if args.directory and not args.directory.is_dir():
        parser.error("--directory must point to an existing folder")
    env["INKWELL_SHORTCUT_DIR"] = str(args.directory.resolve()) if args.directory else ""
    script = r"""
        $ErrorActionPreference = 'Stop'
        $directory = $env:INKWELL_SHORTCUT_DIR
        if (!$directory) {
            $directory = [Environment]::GetFolderPath('DesktopDirectory')
        }
        $path = Join-Path $directory 'InkWell.lnk'
        $shell = New-Object -ComObject WScript.Shell
        $shortcut = $shell.CreateShortcut($path)
        $shortcut.TargetPath = $env:INKWELL_PYTHONW
        $launcher = Join-Path $env:INKWELL_ROOT 'Start Inkwell.pyw'
        $shortcut.Arguments = '"' + $launcher + '"'
        $shortcut.WorkingDirectory = $env:INKWELL_ROOT
        $shortcut.IconLocation = (Join-Path $env:INKWELL_ROOT 'web\inkwell.ico') + ',0'
        $shortcut.Description = 'Open InkWell PDF editor'
        $shortcut.Save()
        Write-Output "Created $path"
    """
    result = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script], env=env)
    return result.returncode


if __name__ == "__main__":
    raise SystemExit(main())

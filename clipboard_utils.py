import subprocess
import os
from PyQt6.QtWidgets import QApplication
from PyQt6.QtCore import QUrl, QMimeData

def copy_file_to_clipboard(filepath):
    """
    Copies a file to the clipboard using PowerShell.
    This mimics the behavior of selecting a file in Explorer and pressing Ctrl+C.
    
    Fallback to Qt's clipboard mechanism if PowerShell fails.
    """
    filepath = os.path.abspath(filepath)
    if not os.path.exists(filepath):
        return False, "File does not exist"

    # Strategy 1: PowerShell (Native / Robust)
    # Set-Clipboard mimics Explorer copy perfectly. The path goes in through an
    # environment variable, not the command text, so a quote in it (D'Amico)
    # can't break the command, and -LiteralPath keeps [ ] from acting as wildcards.
    try:
        cmd = [
            "powershell",
            "-NoProfile",
            "-NonInteractive",
            "-Command",
            "Set-Clipboard -LiteralPath $env:QAR_CLIPBOARD_PATH"
        ]
        env = dict(os.environ, QAR_CLIPBOARD_PATH=filepath)

        # subprocess.run ensures we wait for it to finish
        result = subprocess.run(cmd, capture_output=True, text=True, env=env,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        
        if result.returncode == 0:
            return True, "Copied via PowerShell"
        else:
            print(f"PowerShell Clipboard Error: {result.stderr}")
            # Don't return yet, try Strategy 2
            
    except Exception as e:
        print(f"PowerShell execution failed: {e}")

    # Strategy 2: Qt (Fallback)
    try:
        data = QMimeData()
        url = QUrl.fromLocalFile(filepath)
        data.setUrls([url])
        QApplication.clipboard().setMimeData(data)
        return True, "Copied via Qt (Fallback)"
    except Exception as e:
        return False, f"All methods failed. Qt Error: {e}"

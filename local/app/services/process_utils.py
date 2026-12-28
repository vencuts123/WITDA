import os
import subprocess


def no_console_window_options():
    """Return Windows subprocess options that prevent console windows."""

    if os.name != "nt":
        return {}

    startup_info = subprocess.STARTUPINFO()
    startup_info.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    startup_info.wShowWindow = subprocess.SW_HIDE

    return {
        "creationflags": subprocess.CREATE_NO_WINDOW,
        "startupinfo": startup_info,
        "stdin": subprocess.DEVNULL,
    }

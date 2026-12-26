"""Information shown in the saved report header."""
import platform
import socket


def get_device_information():
    return {"hostname": socket.gethostname(), "operating_system": platform.system(),
            "windows_version": platform.version(), "architecture": platform.machine()}

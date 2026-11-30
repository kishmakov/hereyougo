"""
Bake server address and message length limit into the built package. Should be built on proper machine.
"""

import os
from pathlib import Path

from setuptools import setup
from setuptools.command.build_py import build_py


class BuildPyWithServer(build_py):
    def run(self):
        super().run()
        host = os.environ.get("HEREYOUGO_SERVER_IP")
        port = os.environ.get("HEREYOUGO_SERVER_PORT")
        max_length = os.environ.get("TELEGRAM_MAX_MESSAGE_LENGTH")
        if not host or not port or not max_length:
            raise SystemExit(
                "HEREYOUGO_SERVER_IP, HEREYOUGO_SERVER_PORT and "
                "TELEGRAM_MAX_MESSAGE_LENGTH must be set at build machine"
            )
        target = Path(self.build_lib, "hereyougo", "_server.py")
        target.write_text(
            f"HOST = {host!r}\nPORT = {int(port)}\n"
            f"MAX_MESSAGE_LENGTH = {int(max_length)}\n"
        )


setup(cmdclass={"build_py": BuildPyWithServer})

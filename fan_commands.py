"""Run the installed fan helper and translate its result for the GUI."""

import os
import subprocess


NOT_INSTALLED = 'Fan control is not installed. Run: sudo ./install.sh'
REJECTED = 'The laptop rejected the command'
_HELPER_MESSAGES = {
    3: 'Unsupported laptop model',
    4: 'acpi_call kernel module is not loaded',
    5: REJECTED,
}


def helper_message(returncode: int, stderr: str) -> str | None:
    if returncode == 0:
        return None
    if returncode == 1 and any(
        message in stderr.lower()
        for message in ('password is required', 'not allowed to execute', 'not in the sudoers', 'command not found')
    ):
        return NOT_INSTALLED
    return _HELPER_MESSAGES.get(returncode, REJECTED)


def invoke_helper(helper: str, args: tuple[str, ...], timeout: int = 5) -> str | None:
    try:
        result = subprocess.run(
            ['sudo', '-n', helper, *args],
            capture_output=True, encoding='utf-8', errors='replace',
            env={**os.environ, 'LC_ALL': 'C'}, timeout=timeout,
        )
    except FileNotFoundError:
        return NOT_INSTALLED
    except (OSError, subprocess.TimeoutExpired):
        return REJECTED
    return helper_message(result.returncode, result.stderr)

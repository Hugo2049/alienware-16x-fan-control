"""Run the installed fan helper and translate its result for the GUI."""

import os
import subprocess
from concurrent.futures import ThreadPoolExecutor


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


class FanCommands:
    """Serialize helper calls and restore only after any in-flight call has ended."""

    def __init__(self, helper):
        self.helper = helper
        self.executor = ThreadPoolExecutor(max_workers=1)
        self.pending = set()
        # True while the fans run at slider speeds set by this session; a profile
        # command (sent by every preset) hands fan control back to that profile.
        self.manual_sent = False

    def submit(self, args, on_result):
        self.pending = {job for job in self.pending if not job.done()}
        self.pending.add(self.executor.submit(self._run, args, on_result))

    def _run(self, args, on_result):
        if args[0] in ('cpu', 'gpu'):
            # Set before running: the fan may change even if the helper reports failure.
            self.manual_sent = True
        elif args[0] == 'profile':
            self.manual_sent = False
        on_result(invoke_helper(self.helper, args))

    def close(self, restore, on_closed):
        for job in self.pending:
            job.cancel()
        self.executor.submit(self._finish, restore, on_closed)
        self.executor.shutdown(wait=False)

    def _finish(self, restore, on_closed):
        try:
            if restore and self.manual_sent:
                invoke_helper(self.helper, ('profile', 'balanced'), timeout=3)
        finally:
            on_closed()


class FanSliderDebounce:
    """Send the last requested speed after a pause in changes to that slider."""

    def __init__(self, schedule, cancel_source, send):
        self.schedule = schedule
        self.cancel_source = cancel_source
        self.send = send
        self.sources = {}

    def change(self, side, speed):
        previous = self.sources.pop(side, None)
        if previous is not None:
            self.cancel_source(previous)

        def send_latest():
            del self.sources[side]
            self.send(side, str(speed))
            return False

        self.sources[side] = self.schedule(300, send_latest)

    def cancel(self):
        for source in self.sources.values():
            self.cancel_source(source)
        self.sources.clear()

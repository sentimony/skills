#!/usr/bin/env python3
"""Behavior tests for the with_server readiness boundary."""

import importlib.util
import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch


SCRIPT = Path(__file__).with_name("with_server.py")
SPEC = importlib.util.spec_from_file_location("with_server", SCRIPT)
with_server = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(with_server)


class DeadProcess:
    """A child process that has already exited before readiness probing."""

    def poll(self):
        return 9


class LiveProcess:
    """A child process that remains alive while the readiness probe connects."""

    def poll(self):
        return None


class ExitAfterConnectionFailureProcess:
    """A child that exits while the final connection attempt is in progress."""

    def __init__(self):
        self.exit_codes = iter([None, 9])

    def poll(self):
        return next(self.exit_codes)


class WithServerTests(unittest.TestCase):
    def test_normalize_hosts_defaults_each_server_to_ipv4_loopback(self):
        """Catches a mutation that shares one default or rejects omitted hosts."""
        self.assertEqual(
            with_server.normalize_hosts([], 2), ["127.0.0.1", "127.0.0.1"]
        )

    def test_normalize_hosts_preserves_explicit_ipv6_and_ipv4_order(self):
        """Catches a mutation that overwrites explicit hosts with a default."""
        self.assertEqual(
            with_server.normalize_hosts(["::1", "127.0.0.1"], 2),
            ["::1", "127.0.0.1"],
        )

    def test_is_port_free_probes_the_requested_host(self):
        """Catches a mutation that probes localhost instead of the automation host."""
        with patch.object(
            with_server.socket, "create_connection", return_value=MagicMock()
        ) as connect:
            self.assertFalse(with_server.is_port_free("::1", 4173))
        connect.assert_called_once_with(("::1", 4173), timeout=1)

    def test_wait_for_server_fails_immediately_for_dead_child_with_bounded_log_tail(self):
        """Catches a mutation that waits for a port after the child has exited."""
        with tempfile.NamedTemporaryFile(mode="w", delete=False) as log_file:
            for index in range(55):
                log_file.write(f"entry-{index:02d}{chr(27)}[31m\n")
            log_path = log_file.name

        try:
            start = time.monotonic()
            with self.assertRaises(RuntimeError) as raised:
                with_server.wait_for_server(
                    "127.0.0.1", 4173, DeadProcess(), log_path, timeout=5,
                    poll_interval=0.01,
                )
            elapsed = time.monotonic() - start
        finally:
            Path(log_path).unlink(missing_ok=True)

        message = str(raised.exception)
        self.assertLess(elapsed, 0.2)
        self.assertIn("exit code 9", message)
        self.assertIn("[server log omitted: may contain secrets]", message)
        self.assertNotIn("entry-05", message)
        self.assertNotIn("\x1b", message)

    def test_wait_for_server_connects_to_the_requested_ipv6_host(self):
        """Catches a mutation that probes localhost instead of the readiness host."""
        with patch.object(
            with_server.socket, "create_connection", return_value=MagicMock()
        ) as connect:
            self.assertTrue(with_server.wait_for_server(
                "::1", 4173, LiveProcess(), "/missing-log-is-fine", timeout=1,
            ))
        connect.assert_called_once_with(("::1", 4173), timeout=1)

    def test_wait_for_server_reports_exit_after_final_connection_failure(self):
        """Catches a mutation that labels a last-attempt child exit as a timeout."""
        process = ExitAfterConnectionFailureProcess()
        with (
            patch.object(
                with_server.socket, "create_connection", side_effect=OSError
            ),
            patch.object(with_server.time, "time", side_effect=[0.0, 0.0, 1.0]),
            patch.object(with_server.time, "sleep"),
            self.assertRaises(RuntimeError) as raised,
        ):
            with_server.wait_for_server(
                "127.0.0.1", 4173, process, "/missing-log-is-fine",
                timeout=1, poll_interval=0.1,
            )

        message = str(raised.exception)
        self.assertIn("exit code 9", message)
        self.assertNotIn("within 1s", message)

    def test_cli_reports_dead_child_without_a_python_traceback(self):
        """Catches a mutation that exposes implementation tracebacks to CLI users."""
        command = [
            sys.executable, str(SCRIPT),
            '--server', f'{sys.executable} -c "import sys; print(\'dead child\'); sys.exit(9)"',
            '--host', '127.0.0.1', '--port', '0', '--timeout', '5', '--',
            sys.executable, '-c', 'print("unreachable")',
        ]
        completed = subprocess.run(command, capture_output=True, text=True, timeout=2)

        self.assertEqual(completed.returncode, 1)
        self.assertIn('Error: Server process exited with exit code 9', completed.stderr)
        self.assertIn('[server log omitted: may contain secrets]', completed.stderr)
        self.assertNotIn('dead child', completed.stderr)
        self.assertNotIn('Traceback', completed.stderr)

    def test_cli_normalizes_malformed_server_command(self):
        marker = "PRIVATE_MALFORMED_COMMAND"
        command = [
            sys.executable, str(SCRIPT),
            "--server", f'"{marker}',
            "--host", "127.0.0.1", "--port", "4173", "--",
            sys.executable, "-c", 'print("unreachable")',
        ]
        completed = subprocess.run(command, capture_output=True, text=True, timeout=2)

        self.assertEqual(completed.returncode, 1)
        self.assertEqual(completed.stderr, "Error: Server command is invalid.\n")
        self.assertNotIn(marker, completed.stdout + completed.stderr)
        self.assertNotIn("Traceback", completed.stdout + completed.stderr)

    def test_cli_normalizes_missing_server_executable(self):
        marker = "PRIVATE_MISSING_EXECUTABLE_7F31"
        command = [
            sys.executable, str(SCRIPT),
            "--server", marker,
            "--host", "127.0.0.1", "--port", "4173", "--",
            sys.executable, "-c", 'print("unreachable")',
        ]
        completed = subprocess.run(command, capture_output=True, text=True, timeout=2)

        self.assertEqual(completed.returncode, 1)
        self.assertEqual(
            completed.stderr, "Error: Server command could not be started.\n"
        )
        self.assertNotIn(marker, completed.stdout + completed.stderr)
        self.assertNotIn(tempfile.gettempdir(), completed.stdout + completed.stderr)
        self.assertNotIn("Traceback", completed.stdout + completed.stderr)

    def test_cli_success_path_omits_server_and_command_output(self):
        """Check both server and automation output stay out of the terminal."""
        from synthetic_contract import ALNUM, gen, leaks
        marker = "PRIVATE_LOG_CONTENT_MARKER_9F2C"
        synthetic = gen('command-output', ALNUM, 43)
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]

        with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False) as server_script:
            server_script.write(
                "import socket, sys, time\n"
                f"print({marker!r})\n"
                "sys.stdout.flush()\n"
                "s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)\n"
                "s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)\n"
                f"s.bind(('127.0.0.1', {port}))\n"
                "s.listen(1)\n"
                "time.sleep(30)\n"
            )
            script_path = server_script.name

        command = [
            sys.executable, str(SCRIPT),
            "--server", f"{sys.executable} {script_path}",
            "--host", "127.0.0.1", "--port", str(port), "--timeout", "5", "--",
            sys.executable, "-c", "import os; print(os.environ['SYNTHETIC_TEST_VALUE'])",
        ]
        try:
            completed = subprocess.run(command, capture_output=True, text=True, timeout=10,
                                       env=dict(os.environ, SYNTHETIC_TEST_VALUE=synthetic))
        finally:
            Path(script_path).unlink(missing_ok=True)

        self.assertEqual(completed.returncode, 0)
        self.assertNotIn(marker, completed.stdout)
        self.assertNotIn(marker, completed.stderr)
        self.assertFalse(leaks(completed.stdout + completed.stderr, synthetic), 'command-output')
        self.assertIn('Command output omitted: may contain secrets', completed.stdout)

        self.assertIn('Server log omitted: may contain secrets', completed.stdout)
        self.assertNotIn('Server log:', completed.stdout)

    def test_log_omission_does_not_reveal_synthetic_contract_values(self):
        from synthetic_contract import cases, leaks, self_test
        self_test()
        for case, payload, _, value in cases():
            with tempfile.NamedTemporaryFile(mode='w') as log:
                log.write(payload)
                log.flush()
                output = with_server.sanitize_log_tail(log.name)
            self.assertFalse(leaks(output, value), case)
            self.assertIn('omitted', output)


if __name__ == "__main__":
    unittest.main()

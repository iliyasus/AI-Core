import importlib
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import main


PROJECT_DIR = Path(__file__).resolve().parent
MAIN_SCRIPT = PROJECT_DIR / "main.py"


class MainEntrypointTests(unittest.TestCase):
    def run_main(self, *arguments):
        return subprocess.run(
            [sys.executable, str(MAIN_SCRIPT), *arguments],
            cwd=PROJECT_DIR,
            capture_output=True,
            text=True,
            timeout=30,
        )

    def test_no_arguments_selects_local_server_default(self):
        arguments = [str(MAIN_SCRIPT)]
        with (
            patch.object(sys, "argv", arguments),
            patch("django.core.management.execute_from_command_line") as execute,
        ):
            main.main()

        self.assertEqual(
            arguments,
            [str(MAIN_SCRIPT), "runserver", "127.0.0.1:8001"],
        )
        execute.assert_called_once_with(arguments)

    def test_valid_check_command_is_forwarded_to_django(self):
        result = self.run_main("check")

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("no issues", result.stdout)

    def test_help_option_is_forwarded_to_django(self):
        result = self.run_main("--help")

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("available subcommands:", result.stdout.lower())

    def test_unknown_command_returns_failure(self):
        result = self.run_main("unknown_command")

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("unknown command", (result.stdout + result.stderr).lower())

    def test_invalid_server_port_returns_failure(self):
        result = self.run_main("runserver", "not-a-port")

        self.assertNotEqual(result.returncode, 0)

    def test_importing_launcher_does_not_execute_a_command(self):
        with patch("django.core.management.execute_from_command_line") as execute:
            importlib.reload(main)

        execute.assert_not_called()


if __name__ == "__main__":
    unittest.main()

"""Repository, packaging, workflow, and public-file hygiene tests."""
from __future__ import annotations

import os
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def tracked_files():
    try:
        proc = subprocess.run(
            ["git", "ls-files", "-z"],
            cwd=str(ROOT),
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=10,
        )
        if proc.returncode == 0 and proc.stdout:
            return [item for item in proc.stdout.decode("utf-8", "strict").split("\0") if item]
    except (OSError, subprocess.SubprocessError, UnicodeDecodeError):
        pass
    files = []
    for base, dirnames, filenames in os.walk(str(ROOT)):
        dirnames[:] = [name for name in dirnames if name not in (".git", "__pycache__", "build", "dist") and not name.endswith(".egg-info")]
        for filename in filenames:
            if filename.endswith((".pyc", ".pyo")):
                continue
            files.append(os.path.relpath(os.path.join(base, filename), str(ROOT)).replace(os.sep, "/"))
    return sorted(files)


def read_bytes(path):
    return (ROOT / path).read_bytes()


def repository_files():
    return tracked_files()


class RepositoryHygieneTests(unittest.TestCase):
    def test_no_em_or_en_dash_bytes(self):
        offenders = []
        for name in repository_files():
            data = read_bytes(name)
            if b"\xe2\x80\x94" in data or b"\xe2\x80\x93" in data:
                offenders.append(name)
        self.assertEqual(offenders, [])

    def test_no_local_user_paths(self):
        posix_home = ("/" + "Users" + "/").encode("ascii")
        windows_home = ("\\" + "Users" + "\\").encode("ascii")
        offenders = []
        for name in repository_files():
            data = read_bytes(name)
            if posix_home in data or windows_home in data:
                offenders.append(name)
        self.assertEqual(offenders, [])

    def test_no_personal_mailbox_or_address_fragments(self):
        markers = [
            ("someone" + "@").encode("ascii"),
            ("handle-redacted" + "286").encode("ascii"),
            ("5019" + " Exampleton").encode("ascii"),
        ]
        offenders = []
        for name in repository_files():
            data = read_bytes(name)
            for marker in markers:
                if marker in data:
                    offenders.append(name)
        self.assertEqual(offenders, [])

    def test_no_bytecode_or_build_files_tracked(self):
        offenders = []
        for name in repository_files():
            if "__pycache__" in name or name.endswith((".pyc", ".pyo")):
                offenders.append(name)
            if name.startswith(("build/", "dist/")) or ".egg-info/" in name or name.endswith(".egg-info"):
                offenders.append(name)
        self.assertEqual(offenders, [])

    def test_no_secret_key_files_tracked(self):
        offenders = []
        for name in repository_files():
            lowered = name.lower()
            if lowered.endswith((".pem", ".key", ".p12", ".pfx", ".pypirc")):
                offenders.append(name)
        self.assertEqual(offenders, [])

    def test_expected_project_files_exist(self):
        required = (
            "pyproject.toml",
            "README.md",
            "CONTRIBUTING.md",
            "SECURITY.md",
            "CHANGELOG.md",
            "LICENSE",
            "src/pycroncage/py.typed",
            "src/pycroncage/__init__.py",
            "src/pycroncage/cli.py",
            "scripts/check_dist.py",
            ".github/workflows/ci.yml",
            ".github/workflows/publish.yml",
            "tests/test_api.py",
        )
        files = set(repository_files())
        missing = [name for name in required if name not in files]
        self.assertEqual(missing, [])

    def test_pyproject_zero_runtime_dependencies(self):
        text = (ROOT / "pyproject.toml").read_text("utf-8")
        self.assertIn('dependencies = []', text)
        self.assertIn('requires-python = ">=3.9"', text)
        self.assertIn('pycroncage = "pycroncage.cli:main"', text)
        self.assertIn('pycroncage = ["py.typed"]', text)

    def test_ci_matrix_and_hardening(self):
        text = (ROOT / ".github/workflows/ci.yml").read_text("utf-8")
        self.assertIn("ubuntu-24.04", text)
        for version in ("3.9", "3.10", "3.11", "3.12", "3.13"):
            self.assertIn(version, text)
        self.assertIn("contents: read", text)
        self.assertIn("python3 -m unittest discover -s tests", text)
        self.assertIn("scripts/check_dist.py dist", text)

    def test_publish_oidc_release_only(self):
        text = (ROOT / ".github/workflows/publish.yml").read_text("utf-8")
        self.assertIn("types: [published]", text)
        self.assertIn("id-token: write", text)
        self.assertIn("environment:", text)
        self.assertIn("name: pypi", text)
        self.assertNotIn("workflow_dispatch", text)
        self.assertNotIn("pull_request", text)

    @unittest.skipUnless(os.name == "posix", "POSIX executable modes only")
    def test_check_dist_is_executable(self):
        mode = (ROOT / "scripts/check_dist.py").stat().st_mode
        self.assertTrue(mode & 0o111)

    def test_examples_exist(self):
        files = set(repository_files())
        for name in ("examples/audit_saas.py", "examples/next_runs.py", "examples/jitter_tenants.py"):
            self.assertIn(name, files)

    def test_no_vendor_secret_prefix_literals(self):
        prefixes = [
            ("s" + "k-").encode("ascii"),
            ("gh" + "p_").encode("ascii"),
            ("github" + "_pat_").encode("ascii"),
            ("AK" + "IA").encode("ascii"),
            ("xox" + "b-").encode("ascii"),
            ("nv" + "api-").encode("ascii"),
            ("AI" + "za").encode("ascii"),
        ]
        offenders = []
        for name in repository_files():
            data = read_bytes(name)
            if any(prefix in data for prefix in prefixes):
                offenders.append(name)
        self.assertEqual(offenders, [])

    def test_repository_file_scan_nonempty(self):
        self.assertGreater(len(repository_files()), 20)

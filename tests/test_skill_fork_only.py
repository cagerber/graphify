"""Fork: no skill installs graphify or asks it to call a model.

The shell blocks under test are cut out of the rendered skill files and run
against fake interpreters, so the test covers the text an assistant really runs.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SKILL_FILES = sorted((ROOT / "graphify").glob("skill*.md"))
ALL_FILES = SKILL_FILES + sorted((ROOT / "graphify" / "skills").rglob("*.md")) + sorted(
    (ROOT / "skills" / "graphify").rglob("*.md")
)

INSTALL_TOKENS = (
    "uv tool install",
    "uv tool upgrade",
    "uv tool run",
    "uvx",
    "uv run --with",
    "uv add",
    "uv pip install",
    "uv run graphify",
    "pipx install",
    "pipx run",
    "pip install",
    "--break-system-packages",
)
# A command line that runs one of the subcommands that can call a model.
MODEL_COMMAND = re.compile(
    r"^[^#`]*(?:\bgraphify|-m graphify|graphify-out[\\/]\.graphify_python\)) (extract|cluster-only|label)\b"
)
POSIX_FORM = "GRAPHIFY_BACKEND=none $(cat graphify-out/.graphify_python) -m graphify "
POWERSHELL_FORM = (
    "$env:GRAPHIFY_BACKEND='none'; & (Get-Content graphify-out\\.graphify_python) -m graphify "
)


def _lines():
    for path in ALL_FILES:
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            yield f"{path.relative_to(ROOT)}:{number}", line


def test_scanned_set_is_complete():
    assert len(SKILL_FILES) >= 16
    assert len(ALL_FILES) > len(SKILL_FILES)


@pytest.mark.parametrize("token", INSTALL_TOKENS)
def test_no_skill_installs_or_runs_from_an_index(token):
    assert [where for where, line in _lines() if token in line] == []


def test_no_skill_selects_a_model_backend():
    found = []
    for where, line in _lines():
        if "--backend" in line or re.search(r"backend\s*=\s*[\"']", line):
            found.append(where)
        for value in re.findall(r"GRAPHIFY_BACKEND\s*=\s*['\"]?([\w-]+)", line):
            if value != "none":
                found.append(where)
    assert found == []


def test_model_capable_commands_are_disabled_and_use_the_checked_interpreter():
    commands = [(w, l) for w, l in _lines() if MODEL_COMMAND.search(l)]
    assert commands
    assert [w for w, l in commands if not (l.startswith(POSIX_FORM) or l.startswith(POWERSHELL_FORM))] == []
    for path in ALL_FILES:
        text = path.read_text(encoding="utf-8")
        for sub in ("extract", "cluster-only"):
            if POSIX_FORM + sub in text:
                assert POWERSHELL_FORM + sub in text, f"{path}: no PowerShell form for {sub}"


def test_step_0_runs_the_check_before_its_first_command():
    refs = [p for p in ALL_FILES if p.name == "github-and-merge.md"]
    assert refs
    for path in refs:
        text = path.read_text(encoding="utf-8")
        assert 0 <= text.find("## Interpreter guard for subcommands") < text.find("graphify clone <"), path


@pytest.mark.parametrize("path", SKILL_FILES, ids=lambda p: p.name)
def test_powershell_blocks_apply_the_same_rule(path):
    text = path.read_text(encoding="utf-8")
    blocks = [b for b in re.findall(r"```powershell\n(.*?)\n```", text, re.S) if "$GfProbe" in b]
    if "```powershell\n# Select an installed graphify fork" not in text:
        assert not blocks
        return
    assert len(blocks) == 2  # Step 1 and the subcommand guard
    for block in blocks:
        assert "< (0, 9, 120, 2)" in block
        assert "-ne 'graphify-fork-ok'" in block
        assert "(Split-Path $BinDir -Leaf) -eq 'Scripts'" in block  # system pip, conda
        assert "pipx shims are not supported" in block
        assert "[+]ext[.]" in block
        assert "the graphify on PATH is not an accepted fork build" in block
        assert "Remove-Item -Force -ErrorAction SilentlyContinue graphify-out\\.graphify_python" in block


# --- the POSIX blocks, run for real against fakes ---------------------------

GOOD = "0.9.120+ext.2"


def _check_blocks(name: str) -> dict[str, str]:
    text = (ROOT / "graphify" / name).read_text(encoding="utf-8")
    blocks = [b for b in re.findall(r"```bash\n(.*?)\n```", text, re.S) if "_gf_check" in b]
    assert len(blocks) == 2, f"{name}: expected Step 1 and the guard"
    return {"step1": blocks[0].replace("\nINPUT_PATH\n", "\n.\n"), "guard": blocks[1]}


def _fake_python(path: Path, version: str | None) -> None:
    """A real interpreter that sees only a fake graphifyy of *version*."""
    site = path.parent.parent / "site"
    site.mkdir(parents=True, exist_ok=True)
    if version is not None:
        info = site / f"graphifyy-{version}.dist-info"
        info.mkdir(exist_ok=True)
        (info / "METADATA").write_text(f"Name: graphifyy\nVersion: {version}\n", encoding="utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    # -S hides the real site-packages; sys.executable must name the wrapper.
    path.write_text(
        f"#!{sys.executable} -S\n"
        "import sys\n"
        f"sys.path.append({str(site)!r})\n"
        f"sys.executable = {str(path.absolute())!r}\n"
        "args = sys.argv[1:]\n"
        "assert args[0] == '-c'\n"
        "sys.argv = ['-c', *args[2:]]\n"
        "sys.path.insert(0, '')\n"
        "exec(compile(args[1], '<string>', 'exec'), {'__name__': '__main__'})\n",
        encoding="utf-8",
    )
    path.chmod(0o755)


class World:
    def __init__(self, tmp: Path):
        self.work = tmp / "work"
        self.work.mkdir()
        self.bin = tmp / "bin"
        self.tmp = tmp
        self.log = tmp / "calls.log"
        self.log.write_text("")
        for tool in ("uv", "pip", "pip3", "pipx"):
            self._script(tool, f'echo "{tool} $*" >> "{self.log}"\n')
        for tool in ("head", "sed", "tr", "mkdir", "rm", "cat"):
            os.symlink(shutil.which(tool), self.bin / tool)
        _fake_python(self.bin / "python3", None)

    def _script(self, name: str, body: str) -> None:
        self.bin.mkdir(exist_ok=True)
        target = self.bin / name
        target.write_text("#!/bin/sh\n" + body)
        target.chmod(0o755)

    def venv(self, version: str | None) -> None:
        _fake_python(self.work / ".venv" / "bin" / "python", version)

    def path_graphify(self, version: str | None) -> Path:
        python = self.tmp / "pathenv" / "bin" / "python"
        _fake_python(python, version)
        target = self.bin / "graphify"
        target.write_text(f"#!{python}\n")
        target.chmod(0o755)
        return python

    def run(self, block: str):
        return subprocess.run(
            [shutil.which("bash"), "-c", block],
            cwd=self.work,
            env={"PATH": str(self.bin), "HOME": str(self.tmp)},
            capture_output=True,
            text=True,
            timeout=60,
        )

    @property
    def saved(self) -> Path:
        return self.work / "graphify-out" / ".graphify_python"

    def assert_no_install(self) -> None:
        assert [c for c in self.log.read_text().splitlines() if c != "uv tool dir"] == []


posix_only = pytest.mark.skipif(os.name == "nt", reason="runs the POSIX shell blocks")
HOSTS = ["skill.md", "skill-aider.md", "skill-devin.md"]
BLOCKS = ["step1", "guard"]


@posix_only
@pytest.mark.parametrize("host", HOSTS)
@pytest.mark.parametrize("block", BLOCKS)
@pytest.mark.parametrize("version", [GOOD, "0.9.123+ext.2", "0.10.0+ext.1"])
def test_project_fork_is_accepted(tmp_path, host, block, version):
    world = World(tmp_path)
    world.venv(version)
    result = world.run(_check_blocks(host)[block])
    assert result.returncode == 0, result.stderr
    assert world.saved.read_text() == str(world.work / ".venv" / "bin" / "python")
    world.assert_no_install()


REJECTED = {
    "stock-venv": dict(venv="0.9.123"),
    "first-ext-build": dict(venv="0.9.120+ext.1"),
    "older-base": dict(venv="0.9.99+ext.1"),
    "stock-on-path-beside-good-venv": dict(venv=GOOD, path="0.9.123"),
    "stale-venv-beside-good-path": dict(venv="0.9.61+ext.2", path=GOOD),
    "stock-on-path-only": dict(path="0.9.123"),
    "nothing-installed": dict(),
}


@posix_only
@pytest.mark.parametrize("host", HOSTS)
@pytest.mark.parametrize("block", BLOCKS)
@pytest.mark.parametrize("case", REJECTED)
def test_anything_else_stops_and_leaves_no_saved_interpreter(tmp_path, host, block, case):
    world = World(tmp_path)
    setup = REJECTED[case]
    if "venv" in setup:
        world.venv(setup["venv"])
    if "path" in setup:
        world.path_graphify(setup["path"])
    stale = tmp_path / "stockenv" / "bin" / "python"
    _fake_python(stale, "0.9.123")
    world.saved.parent.mkdir(parents=True)
    world.saved.write_text(str(stale))
    result = world.run(_check_blocks(host)[block])
    assert result.returncode != 0
    assert "Nothing was installed" in result.stderr
    assert not world.saved.exists()
    world.assert_no_install()


@posix_only
@pytest.mark.parametrize("host", HOSTS)
def test_guard_replaces_a_saved_stock_interpreter(tmp_path, host):
    world = World(tmp_path)
    python = world.path_graphify(GOOD)
    stale = tmp_path / "stockenv" / "bin" / "python"
    _fake_python(stale, "0.9.123")
    world.saved.parent.mkdir(parents=True)
    world.saved.write_text(str(stale))
    result = world.run(_check_blocks(host)["guard"])
    assert result.returncode == 0, result.stderr
    assert world.saved.read_text() == str(python)
    world.assert_no_install()


@posix_only
def test_a_project_cannot_pose_as_the_fork_from_the_working_directory(tmp_path):
    world = World(tmp_path)
    info = world.work / "graphifyy-9.9.9+ext.9.dist-info"
    info.mkdir()
    (info / "METADATA").write_text("Name: graphifyy\nVersion: 9.9.9+ext.9\n")
    result = world.run(_check_blocks("skill.md")["step1"])
    assert result.returncode != 0


# --- launchers: read, never run through the wrong program --------------------


def _launcher(world: World, text: str) -> None:
    # `import` is a real program on some machines. A shell that is handed the
    # check would call it.
    world._script("import", f'echo "import $*" >> "{world.log}"\n')
    target = world.bin / "graphify"
    target.write_text(text, encoding="utf-8")
    target.chmod(0o755)


TRAMPOLINES = {
    "uv-single-quoted": "#!/bin/sh\n'''exec' '{py}' \"$0\" \"$@\"\n' '''\n",
    "pip-double-quoted": "#!/bin/sh\n'''exec' \"{py}\" \"$0\" \"$@\"\n' '''\n",
}


@posix_only
@pytest.mark.parametrize("host", HOSTS)
@pytest.mark.parametrize("shape", TRAMPOLINES)
@pytest.mark.parametrize("version,accepted", [(GOOD, True), ("0.9.123", False)])
def test_sh_trampoline_is_read_and_its_python_checked(tmp_path, host, shape, version, accepted):
    world = World(tmp_path)
    python = tmp_path / "a b+c" / "bin" / "python"
    _fake_python(python, version)
    _launcher(world, TRAMPOLINES[shape].format(py=python))
    result = world.run(_check_blocks(host)["guard"])
    if accepted:
        assert result.returncode == 0, result.stderr
        assert world.saved.read_text() == str(python)
    else:
        assert result.returncode != 0
        assert "not an accepted fork build" in result.stderr
    world.assert_no_install()


@posix_only
@pytest.mark.parametrize("shebang", ["#!/bin/sh", "#!/bin/bash", "#!/usr/bin/env bash", "MZ"])
def test_other_launchers_stop_without_being_run(tmp_path, shebang):
    world = World(tmp_path)
    _launcher(world, f'{shebang}\necho "wrapper $*" >> "{world.log}"\n')
    result = world.run(_check_blocks("skill.md")["step1"])
    assert result.returncode != 0
    assert "cannot tell which Python runs the graphify on PATH" in result.stderr
    world.assert_no_install()


@posix_only
@pytest.mark.parametrize("shebang", ["#!/usr/bin/env python3", "#!{py} -sP"])
def test_other_python_shebang_forms_are_accepted(tmp_path, shebang):
    world = World(tmp_path)
    python = world.bin / "python3"
    if "{py}" in shebang:
        python = tmp_path / "c++" / "bin" / "python3.12"
        _fake_python(python, GOOD)
    else:
        python.unlink()
        _fake_python(python, GOOD)
        # sys.executable must be this wrapper, not one beside it
    _launcher(world, shebang.format(py=python) + "\n")
    result = world.run(_check_blocks("skill.md")["step1"])
    assert result.returncode == 0, result.stderr
    assert world.saved.read_text() == str(python.absolute())


@posix_only
def test_exit_status_alone_does_not_accept(tmp_path):
    world = World(tmp_path)
    silent = world.work / ".venv" / "bin" / "python"
    silent.parent.mkdir(parents=True)
    silent.write_text("#!/bin/sh\nexit 0\n")
    silent.chmod(0o755)
    result = world.run(_check_blocks("skill.md")["step1"])
    assert result.returncode != 0
    assert not world.saved.exists()


@posix_only
def test_windows_style_project_environment_keeps_its_pin(tmp_path):
    world = World(tmp_path)
    _fake_python(world.work / ".venv" / "Scripts" / "python.exe", "0.9.61+ext.2")
    world.path_graphify(GOOD)
    result = world.run(_check_blocks("skill.md")["step1"])
    assert result.returncode != 0
    assert ".venv holds a graphify that is not an accepted fork build" in result.stderr

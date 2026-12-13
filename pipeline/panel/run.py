"""Allowlisted subprocess runner for the local control panel.

Only the commands listed in §2 of docs/specs/2026-12-08-control-panel-spec.md
may be built or executed:
- pipeline.episode: new, profile, approve (--source panel), reset-to, status, list
- pipeline.filmcheck: glyphs, frames, fonts
- pipeline.sources
- pipeline.doctor
- pipeline.overnight --dry-run

All commands are built as explicit argument lists using sys.executable and run
with shell=False. Any other module, subcommand, or flag is refused with
DisallowedCommandError.
"""
from __future__ import annotations

import shlex
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from pipeline.config import REPO_ROOT

ALLOWED_MODULES: tuple[str, ...] = (
    "pipeline.episode",
    "pipeline.filmcheck",
    "pipeline.sources",
    "pipeline.doctor",
    "pipeline.overnight",
)
ALLOWED_EPISODE_SUBCOMMANDS: tuple[str, ...] = (
    "new",
    "profile",
    "approve",
    "reset-to",
    "status",
    "list",
)
ALLOWED_FILMCHECK_CHECKS: tuple[str, ...] = ("glyphs", "frames", "fonts")
DEFAULT_TIMEOUT_SECONDS = 60


class DisallowedCommandError(ValueError):
    """Raised when a command or argument is outside the §2 allowlist."""


@dataclass(frozen=True)
class RunResult:
    cmd: list[str]
    cmd_display: str
    exit_code: int
    stdout: str
    stderr: str

    @property
    def ok(self) -> bool:
        return self.exit_code == 0


def format_command(cmd: list[str]) -> str:
    """Shell-escaped display string for previewing or showing a command."""
    return shlex.join(cmd)


def _require_arg(value: str | Path | None, label: str) -> str:
    if value is None:
        raise DisallowedCommandError(f"{label} is required")
    text = str(value)
    if not text.strip():
        raise DisallowedCommandError(f"{label} must not be empty")
    if text.startswith("-"):
        raise DisallowedCommandError(f"{label} must not start with '-'")
    if any(ch in text for ch in ("\x00", "\n", "\r")):
        raise DisallowedCommandError(f"{label} contains forbidden control characters")
    return text


def _validate_note(note: str | None) -> str | None:
    if note is None:
        return None
    if not isinstance(note, str):
        raise DisallowedCommandError("note must be a string")
    if "\x00" in note:
        raise DisallowedCommandError("note contains NUL byte")
    return note


def _parse_flag_pairs(
    args: list[str],
    allowed_flags: set[str],
    *,
    label_prefix: str = "option",
) -> dict[str, str]:
    parsed: dict[str, str] = {}
    i = 0
    while i < len(args):
        flag = args[i]
        if flag not in allowed_flags:
            raise DisallowedCommandError(f"disallowed {label_prefix}: {flag!r}")
        if flag in parsed:
            raise DisallowedCommandError(f"duplicate option: {flag!r}")
        if i + 1 >= len(args):
            raise DisallowedCommandError(f"missing value for {flag!r}")
        parsed[flag] = _require_arg(args[i + 1], flag)
        i += 2
    return parsed


def validate_argv(
    cmd: list[str],
    *,
    python_executable: str | None = None,
) -> list[str]:
    """Verify that cmd is an exact §2 allowlisted argv list; raise DisallowedCommandError otherwise."""
    if not isinstance(cmd, list) or not cmd or not all(isinstance(x, str) for x in cmd):
        raise DisallowedCommandError("command must be a non-empty list of strings")
    if any("\x00" in x for x in cmd):
        raise DisallowedCommandError("command contains NUL byte")

    expected_py = python_executable or sys.executable
    if cmd[0] != expected_py:
        raise DisallowedCommandError(f"disallowed executable {cmd[0]!r}; must use {expected_py!r}")
    if len(cmd) < 3 or cmd[1] != "-m" or cmd[2] not in ALLOWED_MODULES:
        mod = cmd[2] if len(cmd) >= 3 else None
        raise DisallowedCommandError(f"disallowed module {mod!r}")

    module = cmd[2]
    rest = cmd[3:]

    if module == "pipeline.episode":
        if len(rest) >= 2 and rest[0] == "--config":
            _require_arg(rest[1], "--config")
            rest = rest[2:]
        if not rest or rest[0] not in ALLOWED_EPISODE_SUBCOMMANDS:
            sub = rest[0] if rest else None
            raise DisallowedCommandError(f"disallowed pipeline.episode subcommand {sub!r}")
        sub, args = rest[0], rest[1:]
        if sub == "list":
            if args:
                raise DisallowedCommandError("pipeline.episode list takes no extra arguments")
        elif sub == "status":
            if len(args) != 1:
                raise DisallowedCommandError("pipeline.episode status requires exactly <slug>")
            _require_arg(args[0], "slug")
        elif sub == "reset-to":
            if len(args) != 2:
                raise DisallowedCommandError("pipeline.episode reset-to requires <slug> <state>")
            _require_arg(args[0], "slug")
            _require_arg(args[1], "state")
        elif sub == "approve":
            if len(args) < 2:
                raise DisallowedCommandError("pipeline.episode approve requires <slug> <gate>")
            _require_arg(args[0], "slug")
            if args[1] not in ("1", "2", "3"):
                raise DisallowedCommandError(f"gate must be 1, 2, or 3, got {args[1]!r}")
            tail = args[2:]
            seen_note = False
            seen_source = False
            i = 0
            while i < len(tail):
                tok = tail[i]
                if tok.startswith("--note="):
                    if seen_note:
                        raise DisallowedCommandError("duplicate --note")
                    _validate_note(tok[len("--note="):])
                    seen_note = True
                    i += 1
                elif tok == "--note":
                    if seen_note or i + 1 >= len(tail):
                        raise DisallowedCommandError("invalid --note usage")
                    _validate_note(tail[i + 1])
                    seen_note = True
                    i += 2
                elif tok == "--source":
                    if seen_source or i + 1 >= len(tail) or tail[i + 1] != "panel":
                        raise DisallowedCommandError("approve must pass --source panel")
                    seen_source = True
                    i += 2
                else:
                    raise DisallowedCommandError(f"disallowed approve argument {tok!r}")
            if not seen_source:
                raise DisallowedCommandError("approve from panel must pass --source panel")
        elif sub == "new":
            if not args:
                raise DisallowedCommandError("pipeline.episode new requires <slug>")
            _require_arg(args[0], "slug")
            _parse_flag_pairs(args[1:], {"--pipeline", "--category", "--language", "--style"})
        elif sub == "profile":
            if not args:
                raise DisallowedCommandError("pipeline.episode profile requires <slug>")
            _require_arg(args[0], "slug")
            _parse_flag_pairs(args[1:], {"--category", "--language", "--style"})
        return list(cmd)

    if module == "pipeline.filmcheck":
        if not rest or rest[0] not in ALLOWED_FILMCHECK_CHECKS:
            chk = rest[0] if rest else None
            raise DisallowedCommandError(f"disallowed filmcheck check {chk!r}")
        check = rest[0]
        allowed = {"--episode", "--config"} | ({"--size"} if check == "frames" else set())
        opts = _parse_flag_pairs(rest[1:], allowed)
        if "--episode" not in opts:
            raise DisallowedCommandError("pipeline.filmcheck requires --episode")
        return list(cmd)

    if module == "pipeline.sources":
        opts = _parse_flag_pairs(rest, {"--episode", "--config"})
        if "--episode" not in opts:
            raise DisallowedCommandError("pipeline.sources requires --episode")
        return list(cmd)

    if module == "pipeline.doctor":
        _parse_flag_pairs(rest, {"--config"})
        return list(cmd)

    if module == "pipeline.overnight":
        if "--dry-run" not in rest:
            raise DisallowedCommandError("pipeline.overnight is only allowed with --dry-run")
        filtered = [tok for tok in rest if tok != "--dry-run"]
        if len(rest) - len(filtered) != 1:
            raise DisallowedCommandError("duplicate --dry-run")
        _parse_flag_pairs(filtered, {"--episode", "--config"})
        return list(cmd)

    raise DisallowedCommandError(f"disallowed module {module!r}")


def build_command(
    module: str,
    *,
    subcommand: str | None = None,
    slug: str | None = None,
    gate: int | None = None,
    state: str | None = None,
    note: str | None = None,
    pipeline: str | None = None,
    category: str | None = None,
    language: str | None = None,
    style: str | None = None,
    check: str | None = None,
    size: str | None = None,
    dry_run: bool | None = None,
    config: Path | str | None = None,
    python_executable: str | None = None,
) -> list[str]:
    """Build and validate an allowlisted argv list for a §2 command."""
    if module not in ALLOWED_MODULES:
        raise DisallowedCommandError(f"disallowed module {module!r}")

    py = python_executable or sys.executable
    cmd: list[str] = [py, "-m", module]
    cfg_arg = ["--config", _require_arg(config, "config")] if config is not None else []

    if module == "pipeline.episode":
        if subcommand not in ALLOWED_EPISODE_SUBCOMMANDS:
            raise DisallowedCommandError(f"disallowed pipeline.episode subcommand {subcommand!r}")
        cmd.extend(cfg_arg)
        cmd.append(subcommand)
        if subcommand == "list":
            pass
        elif subcommand == "status":
            cmd.append(_require_arg(slug, "slug"))
        elif subcommand == "reset-to":
            cmd.append(_require_arg(slug, "slug"))
            cmd.append(_require_arg(state, "state"))
        elif subcommand == "approve":
            cmd.append(_require_arg(slug, "slug"))
            if isinstance(gate, bool) or gate not in (1, 2, 3):
                raise DisallowedCommandError(f"gate must be 1, 2, or 3, got {gate!r}")
            cmd.append(str(gate))
            validated_note = _validate_note(note)
            if validated_note:
                if validated_note.startswith("-"):
                    cmd.append(f"--note={validated_note}")
                else:
                    cmd.extend(["--note", validated_note])
            cmd.extend(["--source", "panel"])
        elif subcommand == "new":
            cmd.append(_require_arg(slug, "slug"))
            if pipeline:
                cmd.extend(["--pipeline", _require_arg(pipeline, "pipeline")])
            if category:
                cmd.extend(["--category", _require_arg(category, "category")])
            if language:
                cmd.extend(["--language", _require_arg(language, "language")])
            if style:
                cmd.extend(["--style", _require_arg(style, "style")])
        elif subcommand == "profile":
            cmd.append(_require_arg(slug, "slug"))
            if category:
                cmd.extend(["--category", _require_arg(category, "category")])
            if language:
                cmd.extend(["--language", _require_arg(language, "language")])
            if style:
                cmd.extend(["--style", _require_arg(style, "style")])

    elif module == "pipeline.filmcheck":
        if check not in ALLOWED_FILMCHECK_CHECKS:
            raise DisallowedCommandError(f"disallowed filmcheck check {check!r}")
        cmd.extend([check, "--episode", _require_arg(slug, "episode")])
        if size is not None:
            if check != "frames":
                raise DisallowedCommandError("--size is only valid for filmcheck frames")
            cmd.extend(["--size", _require_arg(size, "size")])
        cmd.extend(cfg_arg)

    elif module == "pipeline.sources":
        cmd.extend(["--episode", _require_arg(slug, "episode")])
        cmd.extend(cfg_arg)

    elif module == "pipeline.doctor":
        cmd.extend(cfg_arg)

    elif module == "pipeline.overnight":
        if dry_run is False:
            raise DisallowedCommandError("pipeline.overnight is only allowed with --dry-run")
        cmd.append("--dry-run")
        if slug is not None:
            cmd.extend(["--episode", _require_arg(slug, "episode")])
        cmd.extend(cfg_arg)

    return validate_argv(cmd, python_executable=py)


# -- typed command builders -------------------------------------------------

def episode_new_cmd(
    slug: str,
    *,
    category: str | None = None,
    language: str | None = None,
    style: str | None = None,
    pipeline: str = "A",
    config: Path | str | None = None,
) -> list[str]:
    return build_command(
        "pipeline.episode",
        subcommand="new",
        slug=slug,
        pipeline=pipeline,
        category=category,
        language=language,
        style=style,
        config=config,
    )


def episode_profile_cmd(
    slug: str,
    *,
    category: str | None = None,
    language: str | None = None,
    style: str | None = None,
    config: Path | str | None = None,
) -> list[str]:
    return build_command(
        "pipeline.episode",
        subcommand="profile",
        slug=slug,
        category=category,
        language=language,
        style=style,
        config=config,
    )


def episode_approve_cmd(
    slug: str,
    gate: int,
    *,
    note: str = "",
    config: Path | str | None = None,
) -> list[str]:
    return build_command(
        "pipeline.episode",
        subcommand="approve",
        slug=slug,
        gate=gate,
        note=note,
        config=config,
    )


def episode_reset_to_cmd(
    slug: str,
    state: str,
    *,
    config: Path | str | None = None,
) -> list[str]:
    return build_command(
        "pipeline.episode",
        subcommand="reset-to",
        slug=slug,
        state=state,
        config=config,
    )


def episode_status_cmd(
    slug: str,
    *,
    config: Path | str | None = None,
) -> list[str]:
    return build_command("pipeline.episode", subcommand="status", slug=slug, config=config)


def episode_list_cmd(*, config: Path | str | None = None) -> list[str]:
    return build_command("pipeline.episode", subcommand="list", config=config)


def filmcheck_cmd(
    check: str,
    slug: str,
    *,
    size: str | None = None,
    config: Path | str | None = None,
) -> list[str]:
    return build_command(
        "pipeline.filmcheck",
        check=check,
        slug=slug,
        size=size,
        config=config,
    )


def sources_cmd(slug: str, *, config: Path | str | None = None) -> list[str]:
    return build_command("pipeline.sources", slug=slug, config=config)


def doctor_cmd(*, config: Path | str | None = None) -> list[str]:
    return build_command("pipeline.doctor", config=config)


def overnight_dry_run_cmd(
    *,
    episode: str | None = None,
    config: Path | str | None = None,
) -> list[str]:
    return build_command("pipeline.overnight", slug=episode, dry_run=True, config=config)


# -- execution --------------------------------------------------------------

def run_argv(
    cmd: list[str],
    *,
    runner: Callable[[list[str]], RunResult] | None = None,
    timeout: int = DEFAULT_TIMEOUT_SECONDS,
    python_executable: str | None = None,
) -> RunResult:
    """Validate an argv list against the §2 allowlist and run it with shell=False."""
    validated = validate_argv(cmd, python_executable=python_executable)
    if runner is not None:
        return runner(validated)
    try:
        proc = subprocess.run(
            validated,
            capture_output=True,
            text=True,
            check=False,
            shell=False,
            cwd=REPO_ROOT,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as exc:
        out = exc.stdout if isinstance(exc.stdout, str) else (exc.stdout or b"").decode(errors="replace")
        err = exc.stderr if isinstance(exc.stderr, str) else (exc.stderr or b"").decode(errors="replace")
        timeout_msg = f"command timed out after {timeout}s"
        stderr = f"{err}\n{timeout_msg}".strip() if err else timeout_msg
        return RunResult(
            cmd=validated,
            cmd_display=format_command(validated),
            exit_code=124,
            stdout=out,
            stderr=stderr,
        )
    return RunResult(
        cmd=validated,
        cmd_display=format_command(validated),
        exit_code=proc.returncode,
        stdout=proc.stdout,
        stderr=proc.stderr,
    )


def run_episode_new(
    slug: str,
    *,
    category: str | None = None,
    language: str | None = None,
    style: str | None = None,
    pipeline: str = "A",
    config: Path | str | None = None,
    runner: Callable[[list[str]], RunResult] | None = None,
) -> RunResult:
    return run_argv(
        episode_new_cmd(
            slug,
            category=category,
            language=language,
            style=style,
            pipeline=pipeline,
            config=config,
        ),
        runner=runner,
    )


def run_episode_profile(
    slug: str,
    *,
    category: str | None = None,
    language: str | None = None,
    style: str | None = None,
    config: Path | str | None = None,
    runner: Callable[[list[str]], RunResult] | None = None,
) -> RunResult:
    return run_argv(
        episode_profile_cmd(
            slug,
            category=category,
            language=language,
            style=style,
            config=config,
        ),
        runner=runner,
    )


def run_episode_approve(
    slug: str,
    gate: int,
    *,
    note: str = "",
    config: Path | str | None = None,
    runner: Callable[[list[str]], RunResult] | None = None,
) -> RunResult:
    return run_argv(
        episode_approve_cmd(slug, gate, note=note, config=config),
        runner=runner,
    )


def run_episode_reset_to(
    slug: str,
    state: str,
    *,
    config: Path | str | None = None,
    runner: Callable[[list[str]], RunResult] | None = None,
) -> RunResult:
    return run_argv(episode_reset_to_cmd(slug, state, config=config), runner=runner)


def run_episode_status(
    slug: str,
    *,
    config: Path | str | None = None,
    runner: Callable[[list[str]], RunResult] | None = None,
) -> RunResult:
    return run_argv(episode_status_cmd(slug, config=config), runner=runner)


def run_episode_list(
    *,
    config: Path | str | None = None,
    runner: Callable[[list[str]], RunResult] | None = None,
) -> RunResult:
    return run_argv(episode_list_cmd(config=config), runner=runner)


def run_filmcheck(
    check: str,
    slug: str,
    *,
    size: str | None = None,
    config: Path | str | None = None,
    runner: Callable[[list[str]], RunResult] | None = None,
) -> RunResult:
    return run_argv(filmcheck_cmd(check, slug, size=size, config=config), runner=runner)


def run_sources(
    slug: str,
    *,
    config: Path | str | None = None,
    runner: Callable[[list[str]], RunResult] | None = None,
) -> RunResult:
    return run_argv(sources_cmd(slug, config=config), runner=runner)


def run_doctor(
    *,
    config: Path | str | None = None,
    runner: Callable[[list[str]], RunResult] | None = None,
) -> RunResult:
    return run_argv(doctor_cmd(config=config), runner=runner)


def run_overnight_dry_run(
    *,
    episode: str | None = None,
    config: Path | str | None = None,
    runner: Callable[[list[str]], RunResult] | None = None,
) -> RunResult:
    return run_argv(overnight_dry_run_cmd(episode=episode, config=config), runner=runner)

"""Shell completion command."""

from __future__ import annotations

from typing import Annotated

import typer

from unity_cli.cli.exit_codes import ExitCode
from unity_cli.cli.output import get_err_console, is_no_color

_COMPLETION_SCRIPTS = {
    "zsh": """#compdef u unity-cli

_unity_cli() {
  eval $(env _TYPER_COMPLETE_ARGS="${words[1,$CURRENT]}" _U_COMPLETE=complete_zsh u)
}

_unity_cli "$@"
""",
    "bash": """_unity_cli() {
  local IFS=$'\\n'
  COMPREPLY=($(env COMP_WORDS="${COMP_WORDS[*]}" COMP_CWORD=$COMP_CWORD _U_COMPLETE=complete_bash u))
  return 0
}

complete -o default -F _unity_cli u unity-cli
""",
    "fish": """complete -c u -f -a "(env _U_COMPLETE=complete_fish _TYPER_COMPLETE_FISH_ACTION=get-args _TYPER_COMPLETE_ARGS=(commandline -cp) u)"
complete -c unity-cli -f -a "(env _U_COMPLETE=complete_fish _TYPER_COMPLETE_FISH_ACTION=get-args _TYPER_COMPLETE_ARGS=(commandline -cp) u)"
""",
    "powershell": """Register-ArgumentCompleter -Native -CommandName u,'unity-cli' -ScriptBlock {
    param($wordToComplete, $commandAst, $cursorPosition)
    $env:_TYPER_COMPLETE_ARGS = $commandAst.ToString()
    $env:_TYPER_COMPLETE_WORD_TO_COMPLETE = $wordToComplete
    $env:_U_COMPLETE = "complete_powershell"
    try {
        u | ForEach-Object {
            $parts = $_ -split ':::', 2
            $text = $parts[0]
            $desc = if ($parts.Count -ge 2) { $parts[1] } else { $text }
            [System.Management.Automation.CompletionResult]::new($text, $text, 'ParameterValue', $desc)
        }
    } finally {
        Remove-Item Env:_TYPER_COMPLETE_ARGS -ErrorAction SilentlyContinue
        Remove-Item Env:_TYPER_COMPLETE_WORD_TO_COMPLETE -ErrorAction SilentlyContinue
        Remove-Item Env:_U_COMPLETE -ErrorAction SilentlyContinue
    }
}
""",
}


def register(app: typer.Typer) -> None:
    @app.command("completion")
    def completion(
        shell: Annotated[
            str | None,
            typer.Option("--shell", "-s", help="Shell type: zsh, bash, fish, powershell"),
        ] = None,
    ) -> None:
        """Generate shell completion script.

        Examples:
            u completion -s zsh > ~/.zsh/completions/_unity-cli
            u completion -s bash >> ~/.bashrc
            u completion -s fish > ~/.config/fish/completions/unity-cli.fish
            u completion -s powershell >> $PROFILE
        """
        import os
        import sys

        # Auto-detect shell if not specified
        if shell is None:
            shell_env = os.environ.get("SHELL", "")
            if "zsh" in shell_env:
                shell = "zsh"
            elif "bash" in shell_env:
                shell = "bash"
            elif "fish" in shell_env:
                shell = "fish"
            elif os.environ.get("PSModulePath") or sys.platform == "win32":  # noqa: SIM112
                shell = "powershell"
            else:
                shell = "zsh"

        shell = shell.lower()
        if shell not in _COMPLETION_SCRIPTS:
            if is_no_color():
                print(f"Unsupported shell: {shell}", file=sys.stderr)
                print(f"Supported shells: {', '.join(_COMPLETION_SCRIPTS.keys())}", file=sys.stderr)
            else:
                get_err_console().print(f"[red]Unsupported shell: {shell}[/red]")
                get_err_console().print(f"Supported shells: {', '.join(_COMPLETION_SCRIPTS.keys())}")
            raise typer.Exit(ExitCode.USAGE_ERROR)

        # Output script to stdout (no Rich formatting)
        print(_COMPLETION_SCRIPTS[shell], end="")

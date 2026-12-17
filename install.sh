#!/usr/bin/env bash
set -euo pipefail

fail() {
    printf 'Clause: %s\n' "$*" >&2
    exit 1
}

prefix="${CLAUSE_PREFIX:-$HOME/.local}"
venv="$prefix/share/clause/venv"
source="${CLAUSE_SOURCE:-https://github.com/ardajvm/Clause/archive/refs/heads/main.zip}"
export PATH="$prefix/bin:$PATH"

has_python() {
    command -v python3 >/dev/null 2>&1 &&
        python3 -c 'import ensurepip, venv, sys; sys.exit(sys.version_info < (3, 11))'
}

has_python || fail "Python 3.11+ with venv is required."

mkdir -p "$prefix/bin"
if [ -e "$prefix/bin/clause" ] || [ -L "$prefix/bin/clause" ]; then
    if [ ! -L "$prefix/bin/clause" ] || [ "$(readlink "$prefix/bin/clause")" != "$venv/bin/clause" ]; then
        fail "$prefix/bin/clause already exists and is not managed by this installer."
    fi
fi

python3 -m venv "$venv"
"$venv/bin/python" -m pip install --quiet --upgrade "$source"
ln -sfn "$venv/bin/clause" "$prefix/bin/clause"

"$prefix/bin/clause" --version
printf '\nInstalled. Run `clause doctor` to check compilers and `clause config init` to configure.\n'
printf 'If clause is not on your PATH, add:\n  export PATH="%s/bin:$PATH"\n' "$prefix"

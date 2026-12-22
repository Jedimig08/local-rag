#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$PROJECT_DIR"

if [[ ! -f config.toml ]]; then
    cp config.example.toml config.toml
    echo "Created config.toml from config.example.toml"
fi

if ! command -v uv >/dev/null 2>&1; then
    echo "Installing uv..."
    curl -LsSf https://astral.sh/uv/install.sh | sh
    export PATH="$HOME/.local/bin:$PATH"
fi

echo "Synchronizing Python environment..."
uv sync --python 3.11

echo ""
echo "Setup complete."
echo "Run the application with:"
echo "  uv run python main.py"

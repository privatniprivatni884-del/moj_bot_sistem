#!/usr/bin/env bash
# deploy.sh - restart/deploy servisa za Moj Bot Sistem
# Usage:
#   ./deploy.sh
#       Interaktivno: izbor targeta (father / godfather / child)
#   ./deploy.sh father
#   ./deploy.sh godfather
#   ./deploy.sh child <bot-id>
set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$DIR"

TARGET="${1:-}"
BOT_ID="${2:-}"

deploy_father() {
    echo "Deploy father..."
    sudo systemctl restart father-bot || systemctl --user restart father-bot
    sudo systemctl status father-bot --no-pager || systemctl --user status father-bot --no-pager
}

deploy_godfather() {
    echo "Deploy godfather..."
    sudo systemctl restart godfather-bot || systemctl --user restart godfather-bot
    sudo systemctl status godfather-bot --no-pager || systemctl --user status godfather-bot --no-pager
}

deploy_child() {
    if [ -z "$BOT_ID" ]; then
        echo "Greska: za child potreban bot-id: ./deploy.sh child <bot-id>" >&2
        exit 1
    fi
    echo "Deploy child: $BOT_ID"
    sudo systemctl restart "child-bot@$BOT_ID" || systemctl --user restart "child-bot@$BOT_ID"
    sudo systemctl status "child-bot@$BOT_ID" --no-pager || systemctl --user status "child-bot@$BOT_ID" --no-pager
}

case "$TARGET" in
    father)    deploy_father ;;
    godfather) deploy_godfather ;;
    child)     deploy_child ;;
    "")
        echo "Izaberi target:"
        select t in father godfather child; do
            case "$t" in
                father) deploy_father; break ;;
                godfather) deploy_godfather; break ;;
                child)
                    read -r -p "Bot id: " BOT_ID
                    deploy_child
                    break
                    ;;
            esac
        done
        ;;
    *)
        echo "Nepoznat target: $TARGET" >&2
        echo "Koristi: father | godfather | child <bot-id>" >&2
        exit 1
        ;;
esac

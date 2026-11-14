#!/bin/bash
set -e

cd /home/dju/ai-workspace/development/moj_bot_sistem
source .venv/bin/activate

# Secreti dolaze iz .env (gitignored). Bez fallback-a: ako kljuc nedostaje,
# skripta pada odmah umesto da tiho radi sa pogresnim master key-em.
set -a
. ./.env
set +a
: "${BOT_MASTER_KEY:?BOT_MASTER_KEY nije postavljen (vidi .env)}"

echo "🛑 Stopping existing processes..."
pkill -f "src.bot.godfather" 2>/dev/null || true
pkill -f "src.bot.father" 2>/dev/null || true
sleep 2

echo "🚀 Starting Father (port 8001)..."
nohup python -m src.bot.father --father-id=father1 --port=8001 > /tmp/father.log 2>&1 &
FATHER_PID=$!

echo "🚀 Starting Godfather (port 8002)..."
nohup python -m src.bot.godfather > /tmp/godfather.log 2>&1 &
GODFATHER_PID=$!

echo "⏳ Waiting for services to start..."
for i in {1..30}; do
    if curl -s http://localhost:8001/health >/dev/null 2>&1 && curl -s http://localhost:8002/health >/dev/null 2>&1; then
        echo "✅ Services ready!"
        break
    fi
    sleep 1
done

echo ""
echo "📋 Status:"
curl -s http://localhost:8001/health | jq . 2>/dev/null || curl -s http://localhost:8001/health
curl -s http://localhost:8002/health | jq . 2>/dev/null || curl -s http://localhost:8002/health

echo ""
echo "🌐 URLs:"
echo "  Login:      http://localhost:8002/login"
echo "  Dashboard:  http://localhost:8002/dashboard"
echo "  Create Bot: http://localhost:8002/create-bot"
echo "  Father:     http://localhost:8001/health"
echo ""
echo "📝 Logs:"
echo "  tail -f /tmp/godfather.log"
echo "  tail -f /tmp/father.log"
echo ""
echo "🛑 To stop: pkill -f 'src.bot.godfather'; pkill -f 'src.bot.father'"

# Keep script running to keep processes alive
wait $FATHER_PID $GODFATHER_PID

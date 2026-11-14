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

echo "🧪 E2E TEST START"
echo "=================="

# Clean up
pkill -f "src.bot.godfather" 2>/dev/null || true
pkill -f "src.bot.father" 2>/dev/null || true
sleep 2

# Start Father
echo "🚀 Starting Father..."
nohup python -m src.bot.father --father-id=father1 --port=8001 > /tmp/father_e2e.log 2>&1 &
FATHER_PID=$!

# Start Godfather
echo "🚀 Starting Godfather..."
nohup python -m src.bot.godfather > /tmp/godfather_e2e.log 2>&1 &
GODFATHER_PID=$!

# Wait for services
echo "⏳ Waiting for services..."
for i in {1..30}; do
    if curl -s http://localhost:8001/health >/dev/null 2>&1 && curl -s http://localhost:8002/health >/dev/null 2>&1; then
        echo "✅ Services ready!"
        break
    fi
    sleep 1
done

# Test 1: Health checks
echo ""
echo "📋 Test 1: Health checks"
curl -s http://localhost:8001/health | jq . 2>/dev/null || curl -s http://localhost:8001/health
curl -s http://localhost:8002/health | jq . 2>/dev/null || curl -s http://localhost:8002/health

# Test 2: Login
echo ""
echo "🔐 Test 2: Login"
COOKIE=$(curl -s -X POST http://localhost:8002/login \
  -H "Content-Type: application/x-www-form-urlencoded" \
  -d "key=$BOT_MASTER_KEY" -D - | grep -i "set-cookie" | sed 's/.*godfather_sid=/godfather_sid=/' | sed 's/; .*//' | tr -d '\r')
echo "Cookie: ${COOKIE:0:50}..."

# Test 3: Dashboard
echo ""
echo "📊 Test 3: Dashboard"
DASH=$(curl -s -H "Cookie: $COOKIE" http://localhost:8002/dashboard)
if echo "$DASH" | grep -q "Godfather"; then
    echo "✅ Dashboard works"
else
    echo "❌ Dashboard failed"
    echo "$DASH" | head -5
fi

# Test 4: Create bot
echo ""
echo "🤖 Test 4: Create bot"
BOT_ID="test-bot-e2e-$(date +%s)"
CREATE_RESP=$(curl -s -X POST http://localhost:8002/create-bot \
  -H "Content-Type: application/x-www-form-urlencoded" \
  -H "Cookie: $COOKIE" \
  -d "template=frizer&bot_id=$BOT_ID&token=123456:ABC-DEF1234ghIkl-zyx57W2v1u123ew11&owner_telegram_id=1&hosting=client")
echo "Response: $CREATE_RESP"

if echo "$CREATE_RESP" | grep -q "profile"; then
    echo "✅ Create bot works (redirect to profile)"
else
    echo "❌ Create bot failed"
fi

# Test 5: Publish profile
echo ""
echo "📝 Test 5: Publish profile page"
PROFILE_PAGE=$(curl -s -H "Cookie: $COOKIE" http://localhost:8002/publish-profile)
if echo "$PROFILE_PAGE" | grep -q "template"; then
    echo "✅ Publish profile page loads"
else
    echo "❌ Publish profile page failed"
fi

# Test 6: Submit publish profile
echo ""
echo "📤 Test 6: Submit publish profile"
PUBLISH_RESP=$(curl -s -X POST http://localhost:8002/publish-profile \
  -H "Content-Type: application/x-www-form-urlencoded" \
  -H "Cookie: $COOKIE" \
  -d "bot_id=$BOT_ID&telegram_id=123456789&employee_name=TestEmployee")
echo "Response: $PUBLISH_RESP"

if echo "$PUBLISH_RESP" | grep -q "success\|redirect\|profile"; then
    echo "✅ Publish profile works"
else
    echo "❌ Publish profile may have issues"
fi

# Test 7: Check Father logs for bot registration
echo ""
echo "📋 Test 7: Check Father logs for bot registration"
sleep 3
if grep -q "$BOT_ID" /tmp/father_e2e.log 2>/dev/null; then
    echo "✅ Bot registered in Father logs"
    grep "$BOT_ID" /tmp/father_e2e.log | head -3
else
    echo "⚠️  Bot not yet visible in Father logs (may need more time)"
fi

echo ""
echo "=================="
echo "🧪 E2E TEST COMPLETE"
echo "PIDs: Father=$FATHER_PID, Godfather=$GODFATHER_PID"
echo "Logs: /tmp/father_e2e.log, /tmp/godfather_e2e.log"
echo ""
echo "To stop: kill $FATHER_PID $GODFATHER_PID"

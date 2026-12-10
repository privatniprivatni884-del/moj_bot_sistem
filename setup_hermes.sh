#!/bin/bash
# Hermes LLM Integration Setup Script
# Adds required environment variables to .env file

set -e

ENV_FILE="$HOME/ai-workspace/development/moj_bot_sistem/.env"
ENV_EXAMPLE="$HOME/ai-workspace/development/moj_bot_sistem/.env.example"

echo "🔧 Hermes LLM Integration Setup"
echo "================================"
echo ""

# Check if .env exists
if [ ! -f "$ENV_FILE" ]; then
    if [ -f "$ENV_EXAMPLE" ]; then
        echo "📋 .env not found, copying from .env.example..."
        cp "$ENV_EXAMPLE" "$ENV_FILE"
    else
        echo "❌ Neither .env nor .env.example found!"
        exit 1
    fi
else
    echo "✅ .env file exists"
fi

echo ""
echo "🔧 Choose Hermes model provider:"
echo "  1) OpenRouter (recommended) - neuralmagic/hermes-3-70b"
echo "  2) Vertex AI (Google Cloud) - gemini-1.5-pro-002"
echo "  3) Local (Ollama/vLLM) - hermes-3-70b"
echo "  4) Skip - configure manually later"
echo ""
read -p "Choose [1-4]: " CHOICE

case $CHOICE in
    1)
        MODEL="openrouter/neuralmagic/hermes-3-70b"
        echo ""
        read -p "🔑 Enter OpenRouter API Key: " API_KEY
        if [ -z "$API_KEY" ]; then
            echo "❌ API Key required for OpenRouter"
            exit 1
        fi
        BASE_URL="https://openrouter.ai/api/v1"
        ;;
    2)
        MODEL="google/gemini-1.5-pro-002"
        echo ""
        read -p "☁️  Enter Google Cloud Project ID: " PROJECT_ID
        if [ -z "$PROJECT_ID" ]; then
            echo "❌ Project ID required for Vertex AI"
            exit 1
        fi
        echo ""
        read -p "📍 Enter Region (default: us-central1): " REGION
        REGION=${REGION:-us-central1}
        API_KEY=""  # Uses gcloud auth
        ;;
    3)
        MODEL="hermes-3-70b"
        echo ""
        read -p "🏠 Local endpoint URL (default: http://localhost:11434/v1): " BASE_URL
        BASE_URL=${BASE_URL:-http://localhost:11434/v1}
        API_KEY=""  # Local usually doesn't need API key
        ;;
    4)
        echo "⏭️  Skipping model configuration. Configure manually in .env later."
        echo "✅ Setup complete - run 'source ~/.bashrc' or restart terminal"
        exit 0
        ;;
    *)
        echo "❌ Invalid choice"
        exit 1
        ;;
esac

# Backup existing .env
cp "$ENV_FILE" "$ENV_FILE.backup.$(date +%Y%m%d_%H%M%S)"
echo "📦 Backed up .env to .env.backup.$(date +%Y%m%d_%H%M%S)"

# Remove existing Hermes config if exists
sed -i '/^# Hermes LLM Integration/,/^HERMES_BASE_URL=/d' "$ENV_FILE"
sed -i '/^HERMES_MODEL=/d' "$ENV_FILE"
sed -i '/^HERMES_API_KEY=/d' "$ENV_FILE"
sed -i '/^HERMES_BASE_URL=/d' "$ENV_FILE"

# Append new config
cat >> "$ENV_FILE" << EOF

# Hermes LLM Integration (OpenCode subagent)
# Added by setup_hermes.sh on $(date)
HERMES_MODEL=$MODEL
HERMES_API_KEY=$API_KEY
HERMES_BASE_URL=$BASE_URL
EOF

echo ""
echo "✅ Hermes configuration added to .env:"
echo "   HERMES_MODEL=$MODEL"
[ -n "$API_KEY" ] && echo "   HERMES_API_KEY=***hidden***" || echo "   HERMES_API_KEY= (not set - using auth)"
[ -n "$BASE_URL" ] && echo "   HERMES_BASE_URL=$BASE_URL"
echo ""

# Verify .env
echo "📋 Current Hermes config in .env:"
grep -E "^HERMES_" "$ENV_FILE"
echo ""

# Check if OpenCode needs restart
echo "🔄 Next steps:"
echo "  1. Restart OpenCode: exit and run 'opencode' again"
echo "  2. Test: hermes-oc \"Test: Hello Hermes\""
echo "  3. Or use via router: ask-matt-oc → \"Potrebno mi je duboko razmišljanje...\""
echo ""

# Verify .opencode/agent/hermes.json exists
if [ -f "$HOME/ai-workspace/development/moj_bot_sistem/.opencode/agent/hermes.json" ]; then
    echo "✅ OpenCode agent config exists: .opencode/agent/hermes.json"
else
    echo "⚠️  OpenCode agent config missing - creating..."
    mkdir -p "$HOME/ai-workspace/development/moj_bot_sistem/.opencode/agent"
    cat > "$HOME/ai-workspace/development/moj_bot_sistem/.opencode/agent/hermes.json" << 'EOF'
{
  "name": "hermes",
  "description": "Advanced reasoning agent for complex planning and multi-step problem solving",
  "model": "hermes-3-70b",
  "tools": ["read", "write", "edit", "bash", "grep", "glob"],
  "system_prompt": "You are Hermes, an advanced reasoning model specialized in complex planning, multi-step reasoning, and architectural decision making. Break down complex problems into steps, reason through each step thoroughly, and provide clear, actionable solutions."
}
EOF
    echo "✅ Created .opencode/agent/hermes.json"
fi

echo ""
echo "✅ Hermes setup complete!"
echo "   Run 'opencode' to start."
EOF
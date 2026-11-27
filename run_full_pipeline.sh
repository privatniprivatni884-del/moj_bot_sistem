#!/bin/bash
# Automated Main Flow Pipeline Runner
# Usage: ./run_full_pipeline.sh [grill_idea]

set -e

IDEA="${1:-Refaktoring 5 velikih fajlova (>400 linija) na manje module:
1. src/handlers/promotion.py (427 linija) - split na manje module
2. src/handlers/guidance_owner.py (420 linija) - split na manje module  
3. src/bot/child/handlers.py (418 linija) - split na manje module
4. src/godfather/telegram/kb_review.py (404 linija) - split na manje module
5. src/handlers/booking/booking_core.py (401 linija) - split na manje module

Svaki fajl treba da se podeli na logičke module (handlers, services, utils, keyboards, itd.) sa očuvanom funkcionalnošću. Pravila: max 400 linija po fajlu, logička grupacija, očuvanje import putanja.}"

echo "=== Main Flow Automated Pipeline ==="
echo "Idea: $IDEA"
echo ""

cd /home/dju/ai-workspace/development/moj_bot_sistem

# Clean previous state
echo "🧹 Cleaning previous state..."
main-flow clean

# Stage 1: Grill
echo "🔥 Stage 1: Grill..."
main-flow grill "$IDEA" --no-tui

# Stage 2: Spec
echo "📝 Stage 2: Spec..."
main-flow spec --no-tui

# Stage 3: Tickets
echo "🎫 Stage 3: Tickets..."
main-flow tickets --no-tui

# Stage 4: Implement (simulation mode - no API key needed)
echo "🔨 Stage 4: Implement (simulation mode)..."
main-flow implement --no-tui --parallel 1

echo ""
echo "✅ Pipeline completed!"
echo "Status:"
main-flow status

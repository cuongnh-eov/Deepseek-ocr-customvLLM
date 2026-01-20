#!/bin/bash

# ═══════════════════════════════════════════════════════════════════════
# Quick Start Script - Multi-Environment OCR System
# ═══════════════════════════════════════════════════════════════════════

GREEN='\033[0;32m'
BLUE='\033[0;34m'
YELLOW='\033[1;33m'
NC='\033[0m'

echo -e "${BLUE}═══════════════════════════════════════════════════════${NC}"
echo -e "${BLUE}  Multi-Environment OCR System - Quick Start${NC}"
echo -e "${BLUE}═══════════════════════════════════════════════════════${NC}"
echo ""

# Make scripts executable
chmod +x setup_multi_env.sh
chmod +x test_multi_env.sh
chmod +x scripts/worker_*.py

echo -e "${GREEN}Step 1: Setup Conda Environments${NC}"
echo "Run: ./setup_multi_env.sh"
echo ""

echo -e "${GREEN}Step 2: Start Infrastructure${NC}"
echo "Run: docker-compose -f docker-compose.infra.yml up -d"
echo ""

echo -e "${GREEN}Step 3: Start API Server${NC}"
echo "Terminal 1:"
echo "  conda activate Vllm"
echo "  python -m app.main"
echo ""

echo -e "${GREEN}Step 4: Start Celery Worker${NC}"
echo "Terminal 2:"
echo "  conda activate Vllm"
echo "  celery -A app.core.celery_app worker --loglevel=info"
echo ""

echo -e "${GREEN}Step 5: Test System${NC}"
echo "Terminal 3:"
echo "  ./test_multi_env.sh"
echo ""

echo -e "${BLUE}═══════════════════════════════════════════════════════${NC}"
echo ""

read -p "Start setup now? (y/n) " -n 1 -r
echo
if [[ $REPLY =~ ^[Yy]$ ]]; then
    ./setup_multi_env.sh
fi

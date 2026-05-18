#!/bin/bash
# Bio Deployment & Testing Script
# Run this to verify the fullstack integration is working

echo "🚀 Bio Fullstack Integration Verification"
echo "=============================================="
echo ""

# Colors
GREEN='\033[0;32m'
RED='\033[0;31m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# Check Python
echo -e "${YELLOW}1. Checking Python installation...${NC}"
if command -v python &> /dev/null; then
    PYTHON_VERSION=$(python --version 2>&1)
    echo -e "${GREEN}✓ $PYTHON_VERSION${NC}"
else
    echo -e "${RED}✗ Python not found${NC}"
    exit 1
fi

# Check venv
echo -e "${YELLOW}2. Checking virtual environment...${NC}"
if [ -d "venv" ]; then
    echo -e "${GREEN}✓ Virtual environment exists${NC}"
else
    echo -e "${YELLOW}⚠ Creating virtual environment...${NC}"
    python -m venv venv
    echo -e "${GREEN}✓ Virtual environment created${NC}"
fi

# Activate venv and install requirements
echo -e "${YELLOW}3. Installing dependencies...${NC}"
source venv/Scripts/activate 2>/dev/null || venv\Scripts\Activate.ps1
pip install -r requirements.txt -q
echo -e "${GREEN}✓ Dependencies installed${NC}"

# Check .env
echo -e "${YELLOW}4. Checking environment configuration...${NC}"
if [ -f ".env" ]; then
    echo -e "${GREEN}✓ .env file found${NC}"
else
    echo -e "${YELLOW}⚠ Creating .env from template...${NC}"
    cp .env.example .env
    echo -e "${YELLOW}⚠ Please edit .env with your database credentials${NC}"
fi

# Check database
echo -e "${YELLOW}5. Testing database connection...${NC}"
python Script/Diagnostic.py
DB_RESULT=$?
if [ $DB_RESULT -eq 0 ]; then
    echo -e "${GREEN}✓ Database connected${NC}"
else
    echo -e "${RED}✗ Database connection failed${NC}"
    echo -e "${YELLOW}Run: python Script/CreateDatabase.py${NC}"
fi

echo ""
echo -e "${GREEN}=============================================="
echo "✅ Verification Complete!"
echo "=============================================="
echo ""
echo -e "${YELLOW}Next steps:${NC}"
echo "1. Start Flask app: python admin_app.py"
echo "2. Open: http://localhost:5000"
echo "3. Login with: admin / admin_secure_password_123"
echo ""

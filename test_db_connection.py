#!/usr/bin/env python3
"""
Quick database connection test script
Run this to verify your database is working properly
"""

import os
import sys
from dotenv import load_dotenv

# Load environment variables from .env
load_dotenv()

print("=" * 60)
print("DATABASE CONNECTION TEST")
print("=" * 60)

# Check if .env exists
if not os.path.exists('.env'):
    print("\n❌ ERROR: .env file not found!")
    print("\n   Please create .env by copying .env.example:")
    print("   copy .env.example .env")
    print("\n   Then edit .env with your database credentials")
    sys.exit(1)

print("\n✓ .env file found")

# Check environment variables
required_vars = ['DB_SERVER', 'DB_NAME', 'DB_USER', 'DB_PASSWORD', 'DB_DRIVER']
missing_vars = []

for var in required_vars:
    value = os.getenv(var)
    if value:
        # Mask password for security
        display_value = value if var != 'DB_PASSWORD' else '••••••••'
        print(f"✓ {var:15} = {display_value}")
    else:
        print(f"❌ {var:15} = MISSING")
        missing_vars.append(var)

if missing_vars:
    print(f"\n❌ ERROR: Missing environment variables: {', '.join(missing_vars)}")
    print("   Please edit .env file and add the missing values")
    sys.exit(1)

print("\n✓ All environment variables found")

# Try to connect to database
print("\n" + "=" * 60)
print("CONNECTING TO DATABASE...")
print("=" * 60)

try:
    from Script.db_connection import get_cursor
    
    print(f"\nAttempting to connect to:")
    print(f"  Server: {os.getenv('DB_SERVER')}")
    print(f"  Database: {os.getenv('DB_NAME')}")
    print(f"  User: {os.getenv('DB_USER')}")
    
    with get_cursor(commit=False) as cursor:
        cursor.execute("SELECT GETDATE()")
        result = cursor.fetchone()
        current_time = result[0] if result else "Unknown"
        print(f"\n✓ Connected to SQL Server!")
        print(f"✓ Current server time: {current_time}")
    
except Exception as e:
    print(f"\n❌ CONNECTION FAILED!")
    print(f"Error: {str(e)}")
    print("\nTroubleshooting steps:")
    print("  1. Verify SQL Server is running on the specified server")
    print("  2. Check DB_SERVER, DB_USER, DB_PASSWORD in .env are correct")
    print("  3. Verify ODBC Driver 17 for SQL Server is installed")
    print("  4. Check database name (DB_NAME) exists")
    print("  5. Check user has access to the database")
    sys.exit(1)

# Try to query the Users table
print("\n" + "=" * 60)
print("CHECKING DATABASE TABLES...")
print("=" * 60)

try:
    with get_cursor(commit=False) as cursor:
        # Check if Users table exists
        cursor.execute("""
            SELECT COUNT(*) FROM INFORMATION_SCHEMA.TABLES 
            WHERE TABLE_SCHEMA='dbo' AND TABLE_NAME='Users'
        """)
        users_exists = cursor.fetchone()[0]
        
        if users_exists:
            print("\n✓ Users table exists")
            
            # Count users
            cursor.execute("SELECT COUNT(*) FROM dbo.Users")
            user_count = cursor.fetchone()[0]
            print(f"✓ Total users in database: {user_count}")
            
            # List all users
            cursor.execute("SELECT UserId, UID, [Name], Authority FROM dbo.Users")
            rows = cursor.fetchall()
            if rows:
                print("\n  Users in database:")
                for row in rows:
                    print(f"    - ID:{row[0]} UID:{row[1]} Name:{row[2]} Authority:{row[3]}")
            else:
                print("\n  ⓘ No users found (empty table)")
        else:
            print("\n❌ Users table NOT found!")
            print("   Please run: python Script/CreateDatabase.py")
            sys.exit(1)
            
        # Check other tables
        cursor.execute("""
            SELECT COUNT(*) FROM INFORMATION_SCHEMA.TABLES 
            WHERE TABLE_SCHEMA='dbo' 
            AND TABLE_NAME IN ('Lines', 'Machines', 'UserSessions', 'ApplicationConfig')
        """)
        other_count = cursor.fetchone()[0]
        print(f"\n✓ Other required tables: {other_count}/4 found")
        
except Exception as e:
    print(f"\n⚠ Warning: Could not verify tables: {str(e)}")
    print("This may be OK if the database schema hasn't been created yet.")
    print("Run: python Script/CreateDatabase.py")

print("\n" + "=" * 60)
print("✓ DATABASE CONNECTION TEST SUCCESSFUL!")
print("=" * 60)
print("\nYour database is configured and ready to use.")
print("You can now run: python admin_app.py")
print()

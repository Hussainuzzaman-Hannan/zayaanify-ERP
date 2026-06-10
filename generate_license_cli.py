#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Zayaanify License Generator CLI Tool
Command line tool to generate licenses with full features
"""

import sys
import os
from secure_license import SecureLicenseManager

def generate_license_with_features():
    """Generate license with all features from command line"""
    
    print("="*60)
    print("👥 ZAYAANIFY LICENSE GENERATOR (Client Version)")
    print("="*60)
    print()
    
    # Get client details
    hwid = input("Enter Client Hardware ID: ").strip()
    if not hwid:
        print("❌ Hardware ID required!")
        return False
    
    name = input("Enter Client Name: ").strip()
    if not name:
        print("❌ Client name required!")
        return False
    
    try:
        days_input = input("Validity (days) [365]: ").strip()
        days = int(days_input) if days_input else 365
    except:
        days = 365
    
    print()
    print("="*60)
    print("📊 LICENSE LIMITS CONFIGURATION")
    print("="*60)
    print()
    
    try:
        max_students_input = input("Max Students [100]: ").strip()
        max_students = int(max_students_input) if max_students_input else 100
    except:
        max_students = 100
    
    try:
        max_staff_input = input("Max Staff [20]: ").strip()
        max_staff = int(max_staff_input) if max_staff_input else 20
    except:
        max_staff = 20
    
    version = input("Version [Professional]: ").strip() or "Professional"
    
    print()
    print("="*60)
    print("📋 FEATURE MODULES")
    print("="*60)
    print("Available modules: students, staff, finance, attendance, exam")
    print()
    
    # Ask for modules
    use_all = input("Use ALL modules? (y/n) [y]: ").strip().lower()
    
    if use_all == 'n' or use_all == 'no':
        print()
        print("Select modules (press Enter to skip):")
        modules = []
        
        mod_students = input("  Students Module? (y/n) [y]: ").strip().lower()
        if mod_students != 'n':
            modules.append("students")
        
        mod_staff = input("  Staff Module? (y/n) [y]: ").strip().lower()
        if mod_staff != 'n':
            modules.append("staff")
        
        mod_finance = input("  Finance Module? (y/n) [y]: ").strip().lower()
        if mod_finance != 'n':
            modules.append("finance")
        
        mod_attendance = input("  Attendance Module? (y/n) [y]: ").strip().lower()
        if mod_attendance != 'n':
            modules.append("attendance")
        
        mod_exam = input("  Exam Module? (y/n) [y]: ").strip().lower()
        if mod_exam != 'n':
            modules.append("exam")
        
        if not modules:
            modules = ["students", "staff", "finance", "attendance", "exam"]
            print("  ⚠️ No modules selected! Using all modules.")
    else:
        modules = ["students", "staff", "finance", "attendance", "exam"]
    
    print()
    print("="*60)
    print("📋 LICENSE SUMMARY")
    print("="*60)
    print(f"Client Name: {name}")
    print(f"Hardware ID: {hwid}")
    print(f"Valid Days: {days}")
    print(f"Max Students: {max_students}")
    print(f"Max Staff: {max_staff}")
    print(f"Version: {version}")
    print(f"Modules: {', '.join(modules)}")
    print("="*60)
    print()
    
    # Confirm
    confirm = input("Generate license? (y/n) [y]: ").strip().lower()
    if confirm == 'n' or confirm == 'no':
        print("❌ License generation cancelled.")
        return False
    
    print()
    print("⏳ Generating license...")
    
    # Create features dictionary
    features = {
        "max_students": max_students,
        "max_staff": max_staff,
        "version": version,
        "modules": modules
    }
    
    try:
        # Generate license
        manager = SecureLicenseManager()
        license_data = manager.generate_license(name, hwid, days, features)
        
        print()
        print("="*60)
        print("✅ LICENSE GENERATED SUCCESSFULLY!")
        print("="*60)
        print(f"📁 Encrypted License: license.key")
        
        # Generate readable filename
        safe_name = "".join(c for c in name if c.isalnum() or c in "._- ")[:30]
        readable_file = f"license_{safe_name}_{license_data['license_id'][:8]}.json"
        print(f"📄 Readable Copy: {readable_file}")
        print("="*60)
        
        return True
        
    except Exception as e:
        print()
        print("="*60)
        print(f"❌ ERROR: {str(e)}")
        print("="*60)
        return False

if __name__ == "__main__":
    try:
        generate_license_with_features()
    except KeyboardInterrupt:
        print("\n\n❌ Cancelled by user")
    except Exception as e:
        print(f"\n❌ Unexpected error: {e}")
    
    print()
    input("Press Enter to continue...")
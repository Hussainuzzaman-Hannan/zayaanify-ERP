"""
Zayaanify License Generator
এই script টি Zayaanify_Control_Center.bat থেকে call করা হয়
"""
import sys
import os

def generate_for_self():
    """নিজের PC-র জন্য license তৈরি"""
    print("=" * 50)
    print("  🔑 LICENSE GENERATOR - FOR YOURSELF")
    print("=" * 50)
    print()

    name = input("Customer Name: ").strip()
    if not name:
        print("❌ Customer name required!")
        input("\nPress Enter to exit...")
        return

    days_input = input("Validity (days) [365]: ").strip()
    days = int(days_input) if days_input.isdigit() else 365

    print()
    print("📊 LICENSE LIMITS")
    print("-" * 30)

    max_s = input("Max Students [100]: ").strip()
    max_students = int(max_s) if max_s.isdigit() else 100

    max_st = input("Max Staff [20]: ").strip()
    max_staff = int(max_st) if max_st.isdigit() else 20

    version = input("Version [Professional]: ").strip()
    if not version:
        version = "Professional"

    print()
    print("Generating license...")
    print("-" * 30)

    try:
        from secure_license import SecureLicenseManager
        m = SecureLicenseManager()

        features = {
            'max_students': max_students,
            'max_staff': max_staff,
            'version': version,
            'modules': ['students', 'staff', 'finance', 'attendance', 'exam']
        }

        hardware_id = m.hardware_id
        print(f"Hardware ID: {hardware_id}")
        print()

        result = m.generate_license(name, hardware_id, days, features)

        if result:
            print("✅ License generated successfully!")
            print("   File: license.key")
            print(f"   Customer: {name}")
            print(f"   Validity: {days} days")
            print(f"   Max Students: {max_students}")
            print(f"   Max Staff: {max_staff}")
            print(f"   Version: {version}")
        else:
            print("❌ License generation failed!")
            print("   Check secure_license.py")

    except ImportError:
        print("❌ secure_license.py not found!")
        print("   Make sure secure_license.py is in the same folder")
    except Exception as e:
        print(f"❌ Error: {e}")

    print()
    input("Press Enter to exit...")


def generate_for_client():
    """Client-এর জন্য license তৈরি"""
    print("=" * 50)
    print("  👥 LICENSE GENERATOR - FOR CLIENT")
    print("=" * 50)
    print()

    name = input("Client Name: ").strip()
    if not name:
        print("❌ Client name required!")
        input("\nPress Enter to exit...")
        return

    hwid = input("Client Hardware ID: ").strip()
    if not hwid:
        print("❌ Hardware ID required!")
        input("\nPress Enter to exit...")
        return

    days_input = input("Validity (days) [365]: ").strip()
    days = int(days_input) if days_input.isdigit() else 365

    print()
    print("📊 LICENSE LIMITS")
    print("-" * 30)

    max_s = input("Max Students [100]: ").strip()
    max_students = int(max_s) if max_s.isdigit() else 100

    max_st = input("Max Staff [20]: ").strip()
    max_staff = int(max_st) if max_st.isdigit() else 20

    version = input("Version [Professional]: ").strip()
    if not version:
        version = "Professional"

    print()
    print("Generating client license...")
    print("-" * 30)

    try:
        from secure_license import SecureLicenseManager
        m = SecureLicenseManager()

        features = {
            'max_students': max_students,
            'max_staff': max_staff,
            'version': version,
            'modules': ['students', 'staff', 'finance', 'attendance', 'exam']
        }

        result = m.generate_license(name, hwid, days, features)

        if result:
            print("✅ Client license generated successfully!")
            print("   File: license.key")
            print(f"   Client: {name}")
            print(f"   Hardware ID: {hwid[:20]}...")
            print(f"   Validity: {days} days")
            print()
            print("📌 Send the license.key file to the client")
        else:
            print("❌ License generation failed!")
            print("   Check secure_license.py")

    except ImportError:
        print("❌ secure_license.py not found!")
    except Exception as e:
        print(f"❌ Error: {e}")

    print()
    input("Press Enter to exit...")


if __name__ == "__main__":
    # Argument থেকে mode নির্ধারণ
    mode = sys.argv[1] if len(sys.argv) > 1 else "self"

    if mode == "client":
        generate_for_client()
    else:
        generate_for_self()
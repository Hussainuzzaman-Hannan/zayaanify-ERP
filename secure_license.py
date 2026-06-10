import hashlib
import platform
import uuid
import datetime
import json
import os
import sys
import base64
from pathlib import Path
import subprocess
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from cryptography.hazmat.backends import default_backend
import hmac
import time

class SecureLicenseManager:
    def __init__(self):
        self.license_file = "license.key"
        self.hardware_id = self._get_hardware_id()
        
        # আপনার সিক্রেট কী
        self.SECRET_PASSWORD = "ZayaanifyUltraSecure2026!@#$%"
        self.SALT = b'Zayaanify_Salt_12345'
        
        # এনক্রিপশন কী জেনারেট
        self.cipher = self._generate_cipher()
    
    def _generate_cipher(self):
        """এনক্রিপশনের জন্য সাইফার জেনারেট করে"""
        kdf = PBKDF2HMAC(
            algorithm=hashes.SHA256(),
            length=32,
            salt=self.SALT,
            iterations=100000,
            backend=default_backend()
        )
        key = base64.urlsafe_b64encode(kdf.derive(self.SECRET_PASSWORD.encode()))
        return Fernet(key)
    
    def _get_hardware_id(self):
        """ইউনিক হার্ডওয়্যার আইডি জেনারেট"""
        try:
            system_info = []
            
            if platform.system() == "Windows":
                try:
                    output = subprocess.check_output('wmic baseboard get serialnumber', shell=True).decode()
                    serial = output.split('\n')[1].strip()
                    if serial and serial != "To be filled by O.E.M.":
                        system_info.append(f"mb:{serial}")
                except:
                    pass
                
                try:
                    output = subprocess.check_output('wmic bios get serialnumber', shell=True).decode()
                    bios = output.split('\n')[1].strip()
                    if bios:
                        system_info.append(f"bios:{bios}")
                except:
                    pass
                
                try:
                    output = subprocess.check_output('wmic cpu get processorid', shell=True).decode()
                    cpu = output.split('\n')[1].strip()
                    if cpu:
                        system_info.append(f"cpu:{cpu}")
                except:
                    pass
            
            if platform.system() == "Windows":
                try:
                    output = subprocess.check_output('wmic diskdrive where index=0 get serialnumber', shell=True).decode()
                    disk = output.split('\n')[1].strip()
                    if disk:
                        system_info.append(f"disk:{disk}")
                except:
                    pass
            else:
                try:
                    with open('/etc/machine-id', 'r') as f:
                        system_info.append(f"mid:{f.read().strip()}")
                except:
                    pass
            
            mac = ':'.join(['{:02x}'.format((uuid.getnode() >> ele) & 0xff) 
                           for ele in range(0,8*6,8)][::-1])
            system_info.append(f"mac:{mac}")
            
            system_info.append(f"host:{platform.node()}")
            
            combined = '|'.join(system_info)
            hardware_hash = hashlib.sha512(combined.encode()).hexdigest()
            
            return hardware_hash[:48]
            
        except Exception as e:
            print(f"Hardware ID Error: {e}")
            fallback = f"{uuid.getnode()}-{platform.node()}-{platform.processor()}"
            return hashlib.sha512(fallback.encode()).hexdigest()[:48]
    
    def _create_hmac(self, data):
        """ডাটার জন্য HMAC সিগনেচার তৈরি"""
        message = json.dumps(data, sort_keys=True).encode()
        return hmac.new(
            self.SECRET_PASSWORD.encode(),
            message,
            hashlib.sha512
        ).hexdigest()
    
    def generate_license(self, customer_name, hardware_id=None, days_valid=365, features=None):
        """এনক্রিপ্টেড লাইসেন্স জেনারেট করুন"""
        
        if hardware_id:
            target_hardware_id = hardware_id
            print(f"Using provided Hardware ID: {hardware_id[:20]}...")
        else:
            target_hardware_id = self.hardware_id
            print(f"Using your PC's Hardware ID: {self.hardware_id[:20]}...")
        
        expiry_date = datetime.datetime.now() + datetime.timedelta(days=days_valid)
        
        license_data = {
            "customer": customer_name,
            "hardware_id": target_hardware_id,
            "issued": int(time.time()),
            "expires": int(expiry_date.timestamp()),
            "features": features or {
                "max_students": 100,
                "max_staff": 20,
                "version": "Professional",
                "modules": ["students", "staff", "finance", "attendance", "exam"]
            },
            "license_id": str(uuid.uuid4()).upper(),
            "created_by": "Zayaanify_License_Server"
        }
        
        license_data["hmac"] = self._create_hmac(license_data)
        encrypted_data = self._encrypt_license_data(license_data)
        
        with open(self.license_file, 'wb') as f:
            f.write(encrypted_data)
        
        safe_name = "".join(x for x in customer_name if x.isalnum() or x in "._- ")[:30]
        readable_file = f"license_{safe_name}_{datetime.datetime.now().strftime('%Y%m%d')}.json"
        with open(readable_file, 'w', encoding='utf-8') as f:
            display_data = license_data.copy()
            display_data.pop('hmac')
            json.dump(display_data, f, indent=2, ensure_ascii=False)
        
        print("\n" + "="*60)
        print("✅ LICENSE GENERATED SUCCESSFULLY")
        print("="*60)
        print(f"Customer: {customer_name}")
        print(f"Hardware ID: {target_hardware_id[:20]}...")
        print(f"Expires: {expiry_date.strftime('%Y-%m-%d')}")
        print(f"Days Valid: {days_valid}")
        print(f"License ID: {license_data['license_id']}")
        print("-"*60)
        print(f"📁 Encrypted License: {os.path.abspath(self.license_file)}")
        print(f"📄 Readable Copy: {os.path.abspath(readable_file)}")
        print("="*60)
        
        return license_data
    
    def _encrypt_license_data(self, data):
        json_str = json.dumps(data)
        return self.cipher.encrypt(json_str.encode())
    
    def _decrypt_license_data(self, encrypted_data):
        try:
            decrypted = self.cipher.decrypt(encrypted_data)
            return json.loads(decrypted.decode())
        except Exception as e:
            raise Exception("Decryption failed: License file is corrupted or invalid")
    
    def verify_license(self):
        if not os.path.exists(self.license_file):
            return False, "No license file found!", None
        
        try:
            with open(self.license_file, 'rb') as f:
                encrypted_data = f.read()
            
            license_data = self._decrypt_license_data(encrypted_data)
            
            stored_hmac = license_data.pop('hmac', None)
            if not stored_hmac:
                return False, "Invalid license format!", None
            
            calculated_hmac = self._create_hmac(license_data)
            if stored_hmac != calculated_hmac:
                return False, "License has been tampered with!", None
            
            current_hardware = self._get_hardware_id()
            if license_data["hardware_id"] != current_hardware:
                return False, "This license is for another computer!", license_data
            
            current_time = int(time.time())
            if current_time > license_data["expires"]:
                expiry_date = datetime.datetime.fromtimestamp(license_data["expires"])
                return False, f"License expired on {expiry_date.strftime('%Y-%m-%d')}!", license_data
            
            file_modified_time = os.path.getmtime(self.license_file)
            if current_time < file_modified_time - 86400:
                return False, "System time appears to be tampered with!", license_data
            
            expiry_date = datetime.datetime.fromtimestamp(license_data["expires"])
            days_left = (expiry_date - datetime.datetime.now()).days
            return True, f"Valid license. {days_left} days remaining.", license_data
            
        except Exception as e:
            return False, f"Verification error: {str(e)}", None
    
    def get_license_info_display(self):
        is_valid, message, data = self.verify_license()
        
        if not is_valid:
            return {"valid": False, "message": message, "data": None}
        
        issued_date = datetime.datetime.fromtimestamp(data["issued"])
        expiry_date = datetime.datetime.fromtimestamp(data["expires"])
        
        return {
            "valid": True,
            "message": message,
            "data": {
                "customer": data["customer"],
                "license_id": data["license_id"],
                "issued": issued_date.strftime("%Y-%m-%d"),
                "expires": expiry_date.strftime("%Y-%m-%d"),
                "days_left": (expiry_date - datetime.datetime.now()).days,
                "features": data.get("features", {}),
                "hardware_id": data["hardware_id"][:20] + "..."
            }
        }
    
    def deactivate_license(self):
        if os.path.exists(self.license_file):
            backup_name = f"license_deactivated_{int(time.time())}.key"
            os.rename(self.license_file, backup_name)
            return True
        return False


def license_cli():
    """কমান্ড লাইন থেকে লাইসেন্স জেনারেট করার টুল"""
    manager = SecureLicenseManager()
    
    while True:
        print("\n" + "="*60)
        print("ZAYAANIFY LICENSE GENERATOR (ENCRYPTED)")
        print("="*60)
        print("\nOptions:")
        print("1. Generate New License (for yourself)")
        print("2. Generate License for Client")
        print("3. Verify Existing License")
        print("4. Show Current Hardware ID")
        print("5. Deactivate License")
        print("6. Exit")
        
        try:
            choice = input("\nSelect option (1-6): ").strip()
            
            if choice == "1":
                print("\n--- Generate License for Yourself ---")
                customer = input("Customer Name: ").strip()
                if not customer:
                    print("❌ Customer name required!")
                    input("\nPress Enter to continue...")
                    continue
                
                try:
                    days_input = input("Validity (days) [365]: ").strip()
                    days = int(days_input) if days_input else 365
                except:
                    days = 365
                
                print("\nFeature Limits (press Enter for defaults):")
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
                
                features = {
                    "max_students": max_students,
                    "max_staff": max_staff,
                    "version": "Professional"
                }
                
                manager.generate_license(customer, None, days, features)
                input("\nPress Enter to continue...")
                
            elif choice == "2":
                print("\n" + "="*60)
                print("👥 GENERATE LICENSE FOR CLIENT")
                print("="*60)
                
                # ক্লায়েন্টের নাম
                customer = input("\nClient Name: ").strip()
                if not customer:
                    print("❌ Client name required!")
                    input("\nPress Enter to continue...")
                    continue
                
                # Hardware ID
                client_hardware_id = input("Client Hardware ID: ").strip()
                if not client_hardware_id:
                    print("❌ Hardware ID required!")
                    input("\nPress Enter to continue...")
                    continue
                
                # মেয়াদ
                try:
                    days_input = input("Validity (days) [365]: ").strip()
                    days = int(days_input) if days_input else 365
                except:
                    days = 365
                
                # 📊 লাইসেন্স লিমিট ইনপুট
                print("\n📊 ENTER LICENSE LIMITS:")
                print("-" * 30)
                
                # Max Students
                try:
                    max_students_input = input("Max Students [100]: ").strip()
                    max_students = int(max_students_input) if max_students_input else 100
                except ValueError:
                    print("⚠️ Invalid number! Using default 100")
                    max_students = 100
                
                # Max Staff
                try:
                    max_staff_input = input("Max Staff [20]: ").strip()
                    max_staff = int(max_staff_input) if max_staff_input else 20
                except ValueError:
                    print("⚠️ Invalid number! Using default 20")
                    max_staff = 20
                
                # ভার্সন
                version = input("Version [Professional]: ").strip() or "Professional"
                
                # ফিচার ডিকশনারি তৈরি
                features = {
                    "max_students": max_students,
                    "max_staff": max_staff,
                    "version": version,
                    "modules": ["students", "staff", "finance", "attendance", "exam"]
                }
                
                # লাইসেন্স জেনারেট
                manager.generate_license(customer, client_hardware_id, days, features)
                input("\nPress Enter to continue...")
                
            elif choice == "3":
                print("\n--- Verify License ---")
                is_valid, message, data = manager.verify_license()
                if is_valid:
                    print("✅ LICENSE VALID")
                    print(f"Message: {message}")
                    if data:
                        print(f"Customer: {data['customer']}")
                        print(f"License ID: {data['license_id']}")
                        expiry = datetime.datetime.fromtimestamp(data['expires']).strftime('%Y-%m-%d')
                        print(f"Expires: {expiry}")
                        # লিমিট দেখানো
                        if 'features' in data:
                            print(f"Max Students: {data['features'].get('max_students', 'N/A')}")
                            print(f"Max Staff: {data['features'].get('max_staff', 'N/A')}")
                            print(f"Version: {data['features'].get('version', 'N/A')}")
                else:
                    print(f"❌ {message}")
                input("\nPress Enter to continue...")
                
            elif choice == "4":
                print("\n--- Hardware ID ---")
                print(f"Your Hardware ID:\n{manager.hardware_id}")
                print("\nSend this to the license vendor!")
                input("\nPress Enter to continue...")
                
            elif choice == "5":
                if manager.deactivate_license():
                    print("✅ License deactivated")
                else:
                    print("❌ No license found")
                input("\nPress Enter to continue...")
                
            elif choice == "6":
                print("\n👋 Goodbye!")
                break
                
            else:
                print("❌ Invalid option! Please select 1-6")
                input("\nPress Enter to continue...")
                
        except KeyboardInterrupt:
            print("\n\n👋 Goodbye!")
            break
        except Exception as e:
            print(f"❌ Error: {e}")
            input("\nPress Enter to continue...")

if __name__ == "__main__":
    license_cli()
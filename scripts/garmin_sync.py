#!/usr/bin/env python3
import os
import sys
import getpass
import math
import datetime
import json
import requests

# Set output encoding to UTF-8
sys.stdout.reconfigure(encoding='utf-8')

# Helper to load .env variables manually to avoid dependencies
def load_env():
    env = {}
    if os.path.exists(".env"):
        with open(".env", "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    parts = line.split("=", 1)
                    if len(parts) == 2:
                        k, v = parts
                        env[k.strip()] = v.strip().strip('"').strip("'")
    return env

# Convert Python types to Firestore REST API payload types
def to_firestore_value(val):
    if val is None:
        return {"nullValue": None}
    if isinstance(val, bool):
        return {"booleanValue": val}
    if isinstance(val, int):
        return {"integerValue": str(val)}
    if isinstance(val, float):
        # Handle nan or inf
        if math.isnan(val) or math.isinf(val):
            return {"nullValue": None}
        return {"doubleValue": val}
    if isinstance(val, str):
        return {"stringValue": val}
    if isinstance(val, datetime.datetime):
        # Format as ISO 8601 UTC
        iso = val.isoformat()
        if not iso.endswith("Z"):
            iso += "Z"
        return {"timestampValue": iso}
    if isinstance(val, dict):
        return {"mapValue": {"fields": {k: to_firestore_value(v) for k, v in val.items()}}}
    if isinstance(val, list):
        return {"arrayValue": {"values": [to_firestore_value(x) for x in val]}}
    raise ValueError(f"Unsupported type: {type(val)}")

# Map Garmin Activity Types to Momentum.IQ Types
def get_activity_type(type_key):
    k = type_key.lower() if type_key else ""
    if "running" in k:
        return "Run"
    elif "cycling" in k or "biking" in k:
        return "Ride"
    elif "swimming" in k:
        return "Swim"
    elif "hiking" in k:
        return "Hike"
    elif "walking" in k:
        return "Walk"
    elif "strength" in k:
        return "Workout"  # Strength mapped to Workout
    elif "yoga" in k or "flexibility" in k:
        return "Mobility"
    return "Workout"

# Metrics Calculations
def calculate_hr_tss(moving_time, average_heartrate, settings):
    if not average_heartrate or moving_time <= 0:
        return 0
    hr_max = settings.get("maxHeartRate", 190)
    hr_rest = settings.get("restingHeartRate", 50)
    
    # Heart Rate Reserve Percentage
    hrr_pct = (average_heartrate - hr_rest) / (hr_max - hr_rest)
    if hrr_pct <= 0:
        return 0
    
    factor = 1.92
    trimp = (moving_time / 60.0) * hrr_pct * 0.64 * math.exp(factor * hrr_pct)
    return round(trimp)

def calculate_power_tss(moving_time, average_power, settings):
    ftp = settings.get("ftp", 200)
    if not average_power or moving_time <= 0 or ftp <= 0:
        return 0
    np = average_power
    intensity_factor = np / ftp
    tss = (moving_time * np * intensity_factor) / (ftp * 3600.0) * 100.0
    return round(tss)

def calculate_tss(moving_time, average_heartrate, average_power, type_key, settings):
    if average_power:
        return calculate_power_tss(moving_time, average_power, settings)
    if average_heartrate:
        return calculate_hr_tss(moving_time, average_heartrate, settings)
        
    # Duration fallback
    duration_hours = moving_time / 3600.0
    act_type = get_activity_type(type_key).lower()
    
    tss_per_hour = 50
    if act_type == 'hike':
        tss_per_hour = 25
    elif act_type == 'swim':
        tss_per_hour = 40
    elif act_type in ('mobility', 'rest'):
        tss_per_hour = 5
    elif act_type == 'strength' or act_type == 'workout':
        tss_per_hour = 35
        
    return round(duration_hours * tss_per_hour)

def main():
    print("⚡ Momentum.IQ - Garmin Connect Sync Tool 🏃")
    print("------------------------------------------")
    
    env = load_env()
    
    api_key = env.get("VITE_FIREBASE_API_KEY")
    project_id = env.get("VITE_FIREBASE_PROJECT_ID")
    
    if not api_key or not project_id:
        print("❌ Error: Firebase Configuration missing in .env.")
        print("Ensure VITE_FIREBASE_API_KEY and VITE_FIREBASE_PROJECT_ID are set.")
        sys.exit(1)
        
    # Get Garmin credentials
    email = env.get("GARMIN_EMAIL") or os.environ.get("GARMIN_EMAIL")
    password = env.get("GARMIN_PASSWORD") or os.environ.get("GARMIN_PASSWORD")
    
    if not email:
        email = input("Enter Garmin Email: ").strip()
    if not password:
        password = getpass.getpass("Enter Garmin Password: ").strip()
        
    # 1. Firebase Anonymous Authentication
    print("\n🔐 Authenticating with Firebase...")
    auth_url = f"https://identitytoolkit.googleapis.com/v1/accounts:signUp?key={api_key}"
    try:
        r = requests.post(auth_url, json={"returnSecureToken": True})
        r.raise_for_status()
        auth_data = r.json()
        id_token = auth_data["idToken"]
        print("✓ Firebase Authentication Successful.")
    except Exception as e:
        print(f"❌ Firebase Auth Failed: {e}")
        sys.exit(1)
        
    # 2. Fetch User Settings from Firestore (to calculate TSS)
    print("\n⚙️ Fetching athlete settings from Firestore...")
    athlete_id = "garmin_user"
    settings_url = f"https://firestore.googleapis.com/v1/projects/{project_id}/databases/(default)/documents/athletes/{athlete_id}/profile/settings?key={api_key}"
    headers = {"Authorization": f"Bearer {id_token}"}
    
    settings = {"maxHeartRate": 190, "restingHeartRate": 50, "lthr": 165, "ftp": 200, "weight": 70}
    try:
        r = requests.get(settings_url, headers=headers)
        if r.status_code == 200:
            doc_fields = r.json().get("fields", {})
            for k, val_dict in doc_fields.items():
                if "integerValue" in val_dict:
                    settings[k] = int(val_dict["integerValue"])
                elif "doubleValue" in val_dict:
                    settings[k] = float(val_dict["doubleValue"])
            print(f"✓ Settings loaded (FTP={settings['ftp']} W, MaxHR={settings['maxHeartRate']} bpm).")
        else:
            print("✓ Settings not found. Using defaults.")
    except Exception as e:
        print(f"⚠️ Could not fetch settings ({e}). Using defaults.")
        
    # 3. Authenticate with Garmin Connect
    print("\n🛰️ Connecting to Garmin Connect...")
    try:
        from garminconnect import Garmin
        # Import garth to specify a local token cache directory
        import garth
        
        # Set cache dir to project folder to avoid losing token
        garth_cache = os.path.join(os.path.expanduser("~"), ".garth_nudge_cache")
        os.makedirs(garth_cache, exist_ok=True)
        garth.client.storage_dir = garth_cache
        
        # Try to resume cached session first
        garmin_client = Garmin()
        try:
            print("Checking for cached Garmin session...")
            garmin_client.login(garth_cache)
            print("✓ Resumed cached Garmin Connect session.")
        except Exception:
            print("No cached session, logging in using credentials...")
            garmin_client = Garmin(email, password)
            garmin_client.login()
            # Save login for next time
            garmin_client.garth.dump(garth_cache)
            print("✓ Garmin Connect Login Successful and cached.")
            
    except ImportError:
        print("❌ Error: 'garminconnect' python library is not installed.")
        print("Please run: pip install garminconnect garth")
        sys.exit(1)
    except Exception as e:
        print(f"❌ Garmin Connection Failed: {e}")
        sys.exit(1)
        
    # 4. Fetch Activities
    print("\n📥 Fetching last 30 activities from Garmin...")
    try:
        garmin_activities = garmin_client.get_activities(0, 30)
        print(f"✓ Retrieved {len(garmin_activities)} activities.")
    except Exception as e:
        print(f"❌ Failed to fetch activities: {e}")
        sys.exit(1)
        
    # 5. Write to Firestore
    print("\n📤 Syncing to Firebase Firestore...")
    sync_count = 0
    for act in garmin_activities:
        act_id = act.get("activityId")
        act_name = act.get("activityName") or "Garmin Activity"
        
        # Map fields
        start_time_str = act.get("startTimeLocal")
        # Format timezone offsets if needed, or parse
        if start_time_str:
            # Garmin start times: e.g. "2026-07-05 10:00:00"
            # Format to ISO:
            start_date_iso = start_time_str.replace(" ", "T")
        else:
            start_date_iso = datetime.datetime.utcnow().isoformat()
            
        distance = act.get("distance", 0.0)
        moving_time = int(act.get("movingDuration") or act.get("duration") or 0)
        elapsed_time = int(act.get("duration") or 0)
        elevation_gain = act.get("elevationGain", 0.0)
        
        avg_hr = act.get("averageHR")
        max_hr = act.get("maxHR")
        avg_power = act.get("averagePower")
        
        type_obj = act.get("activityType", {})
        type_key = type_obj.get("typeKey", "")
        sport_type = get_activity_type(type_key)
        
        tss_val = calculate_tss(moving_time, avg_hr, avg_power, type_key, settings)
        
        # Build document fields
        doc_data = {
            "id": act_id,
            "name": act_name,
            "type": sport_type,
            "distance": distance,
            "moving_time": moving_time,
            "elapsed_time": elapsed_time,
            "total_elevation_gain": elevation_gain,
            "sport_type": sport_type,
            "start_date": start_date_iso,
            "start_date_local": start_date_iso,
            "timezone": "UTC",
            "average_speed": act.get("averageSpeed", 0.0),
            "max_speed": act.get("maxSpeed", 0.0),
            "average_heartrate": avg_hr or 0,
            "max_heartrate": max_hr or 0,
            "achievement_count": 0,
            "kudos_count": 0,
            "comment_count": 0,
            "athlete_count": 1,
            "map": {},
            "start_latlng": [],
            "end_latlng": [],
            "tss": tss_val,
            "stored_at": datetime.datetime.utcnow(),
            "updated_at": datetime.datetime.utcnow()
        }
        
        # Map to Firestore REST fields schema
        firestore_fields = {k: to_firestore_value(v) for k, v in doc_data.items()}
        payload = {"fields": firestore_fields}
        
        # Firestore document URL (PATCH is a write or overwrite)
        doc_url = f"https://firestore.googleapis.com/v1/projects/{project_id}/databases/(default)/documents/athletes/{athlete_id}/activities/{act_id}?key={api_key}"
        
        try:
            r = requests.patch(doc_url, headers=headers, json=payload)
            if r.status_code == 200:
                print(f"  → Synced: {sport_type} - {act_name} ({start_date_iso.split('T')[0]}) - TSS: {tss_val}")
                sync_count += 1
            else:
                print(f"  ❌ Failed to write activity {act_id}: {r.status_code} - {r.text}")
        except Exception as e:
            print(f"  ❌ Error uploading activity {act_id}: {e}")
            
    print(f"\n🎉 Sync completed! Successfully uploaded {sync_count} activities to Firestore.")
    print("You can now refresh Momentum.IQ web app to view your updated dashboard.")

if __name__ == "__main__":
    main()

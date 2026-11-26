# Implementation Walkthrough - Garmin Sync Integration

We have completed the transition of Momentum.IQ from a Strava-only model to a privacy-first, Garmin-compatible architecture. The app now bypasses the blocked Strava OAuth flow and reads directly from your private Firestore database, which is populated by a local Garmin sync companion script.

---

## 🛠️ Changes Implemented

### 1. Authentication Decoupling
* **`src/context/AuthContext.jsx`**: Added `loginAsLocalAthlete()`, which generates a local mock athlete (`id: "garmin_user"`) and bypasses the Strava OAuth check.
* **`src/pages/Landing.jsx`**: Unpacked the bypass function and added a **"Use Garmin Sync Mode"** login button to the hero carousel slides.

### 2. Strava Sync Interception
* **`src/utils/dataSyncService.js`**: Short-circuited the `syncAllDataToFirebase` and `quickSync` calls. If the athlete's access token is `'local_profile_bypass'`, the app skips fetching from Strava and returns a success status indicating data is managed externally by the Garmin CLI tool.

### 3. Garmin Sync CLI Companion Script
* **`scripts/garmin_sync.py`**: Created a lightweight Python script that:
  1. Authenticates anonymously with Firebase Auth REST endpoints using your existing `VITE_FIREBASE_API_KEY`.
  2. Queries Firestore to fetch your custom heart rate zones, LTHR, and FTP to ensure precise TSS (Training Stress Score) calculations.
  3. Establishes a connection to Garmin Connect (utilizing a local token cache to avoid prompting you for credentials every time).
  4. Maps and computes metrics (hrTSS, powerTSS, or duration fallback) for recent activities.
  5. Syncs activities directly to Firestore via the Firestore REST API under `/athletes/garmin_user/activities/{activity_id}`.
* **`package.json`**: Integrated a shortcut script: `"sync-garmin": "python3 scripts/garmin_sync.py"`.
* **`.env.example`**: Added configuration fields for `GARMIN_EMAIL` and `GARMIN_PASSWORD`.

### 4. UI Dashboard & Activity Log Enhancements
* **`src/pages/Dashboard.jsx`**: Showcases a Garmin Sync alert containing run instructions and updates labels dynamically.
* **`src/pages/Activities.jsx`**: Replaces the Strava button with a "Refresh Garmin Data" button and displays a detailed setup guide banner.

---

## 🚀 Verification & Setup Guide

To run and verify the new setup, follow these steps:

### Step 1: Install Python Dependencies
The sync script uses the community-standard `garminconnect` and `garth` libraries. Install them locally in your python environment:
```bash
pip install garminconnect garth requests
```

### Step 2: Configure Environment (Optional)
Open your `.env` file and add your Garmin credentials:
```env
GARMIN_EMAIL=your.email@example.com
GARMIN_PASSWORD=your_garmin_password
```
*(If you leave these blank, the script will prompt you securely in the terminal.)*

### Step 3: Run the Garmin Sync Script
Run the sync script to pull your activities and push them to Firestore:
```bash
npm run sync-garmin
```
*Note: On your first run, you might be prompted for a Garmin MFA code if your account has 2-factor authentication enabled.*

### Step 4: Run the Web App
Start your local dev server:
```bash
npm run dev
```
1. Open the app in your browser (usually `http://localhost:5173`).
2. On the landing page, click the new **"Use Garmin Sync Mode"** button.
3. You will immediately enter the Dashboard.
4. Click **"Refresh Metrics"** or go to the **Activities** page to see your synchronized Garmin activities!

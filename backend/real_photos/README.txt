Place real-world road defect photographs (JPEG/PNG/WEBP) here when testing locally,
or upload them directly through the Citizen / Inspector "Report Issue" UI.
To switch the platform from synthetic demo scenarios to pure real-world records:
1. Open Settings -> "Purge Synthetic Demo Incidents" (or set SEED_DEMO_DATA=false in backend/.env).
2. Set OPENAI_API_KEY in backend/.env for automated OpenAI Vision segregation & defect classification.

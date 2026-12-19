#!/usr/bin/env python3
"""
TestFlight crash reports and feedback, through the App Store Connect API (the key the TestFlight workflow uses), for
working out why the iPhone app crashed. Writes one text file per report into the output directory; testers' names and
emails are left out.

    asc_crashes.py OUT_DIR [LIMIT]
Needs ASC_KEY_ID, ASC_ISSUER_ID and the key file at ~/private_keys/AuthKey_<id>.p8.
"""
import os, sys, time, json, urllib.request, urllib.error, jwt

KID, ISS = os.environ["ASC_KEY_ID"], os.environ["ASC_ISSUER_ID"]
KEY = open(os.path.expanduser(f"~/private_keys/AuthKey_{KID}.p8")).read()
API = "https://api.appstoreconnect.apple.com"
BUNDLE = "com.hondogarage.roadbook"

def call(path):
    tok = jwt.encode({"iss": ISS, "iat": int(time.time()), "exp": int(time.time()) + 600, "aud": "appstoreconnect-v1"}, KEY, algorithm="ES256", headers={"kid": KID})
    req = urllib.request.Request(path if path.startswith("http") else API + path, headers={"Authorization": f"Bearer {tok}"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r: return json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        print(f"{e.code} {path}: {e.read()[:300]!r}", file=sys.stderr); return None

out, limit = sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 30
os.makedirs(out, exist_ok=True)
app = call(f"/v1/apps?filter[bundleId]={BUNDLE}")["data"][0]["id"]
keep = ["createdDate", "comment", "appPlatform", "devicePlatform", "osVersion", "deviceModel", "architecture", "locale",
        "timeZone", "connectionType", "batteryPercentage", "appUptimeInMilliseconds", "buildBundleId"]
for kind in ["betaFeedbackCrashSubmissions", "betaFeedbackScreenshotSubmissions"]:
    d = call(f"/v1/apps/{app}/{kind}?limit={limit}&sort=-createdDate&include=build&fields[builds]=version")
    if not d: continue
    builds = {b["id"]: b["attributes"].get("version") for b in d.get("included", []) if b["type"] == "builds"}
    for i, s in enumerate(d["data"]):
        a = s["attributes"]
        b = builds.get((s.get("relationships", {}).get("build", {}).get("data") or {}).get("id"), "?")
        text = [f"{kind[12:-11]} {s['id']}  build {b}"] + [f"{k}: {a.get(k)}" for k in keep if a.get(k) is not None]
        if kind == "betaFeedbackCrashSubmissions":
            log = call(f"/v1/betaFeedbackCrashSubmissions/{s['id']}/crashLog")
            text += ["", (log or {}).get("data", {}).get("attributes", {}).get("logText") or "(no crash log)"]
        name = f"{a.get('createdDate','')[:19].replace(':','')}-{kind[12:17]}-{i}.txt"
        open(os.path.join(out, name), "w").write("\n".join(map(str, text)))
        print(name, b, (a.get("comment") or "")[:80].replace("\n", " "))

# Xcode Organizer-style crash signatures for recent builds, when Apple has gathered any
bl = call(f"/v1/builds?filter[app]={app}&sort=-uploadedDate&limit=5&fields[builds]=version,uploadedDate")
for b in (bl or {}).get("data", []):
    sig = call(f"/v1/builds/{b['id']}/diagnosticSignatures?limit=20")
    for g in (sig or {}).get("data", []):
        ga = g["attributes"]; print(f"build {b['attributes']['version']}: {ga.get('diagnosticType')} weight {ga.get('weight')} {ga.get('signature','')[:150]}")
        logs = call(f"/v1/diagnosticSignatures/{g['id']}/logs")
        if logs: open(os.path.join(out, f"diag-{b['attributes']['version']}-{g['id'][:8]}.json"), "w").write(json.dumps(logs, indent=1))

import os
import subprocess
from pathlib import Path

ENGINEER_DIR = Path(__file__).resolve().parent
LOG_FILE = ENGINEER_DIR / "sentinel_logs.log"
REMEDIATION_LOG = ENGINEER_DIR / "remediation_log.md"
ALERT_WINDOW = ENGINEER_DIR / "alert_window.html"
EMAIL_RECIPIENT = os.getenv("ALERT_EMAIL", "")

def send_email_alert(subject, body):
    if not EMAIL_RECIPIENT:
        return
    cmd = (
        f'echo "{body}" | himalaya template send --header "To:{EMAIL_RECIPIENT}" '
        f'--header "Subject:{subject}"'
    )
    subprocess.run(cmd, shell=True)


def analyze_errors():
    if not LOG_FILE.exists():
        return

    with LOG_FILE.open("r", encoding="utf-8") as f:
        logs = f.readlines()

    for line in logs:
        if "ERROR" in line or "CRITICAL" in line:
            with REMEDIATION_LOG.open("a", encoding="utf-8") as r:
                r.write(f"## Error Found: {line}\n")
                r.write("- **Hypothesis**: Likely network instability or API key expiration.\n")
                r.write("- **Action**: Check `TELEGRAM_TOKEN` and connection stability.\n")

            proc = subprocess.Popen(["xdg-open", str(ALERT_WINDOW)])
            if proc.wait() != 0:
                print("Pop-up failed. Sending email alert...")
                send_email_alert(
                    "Alpha Sentinel Critical Alert",
                    f"Error detected: {line}\nRemediation: Check {REMEDIATION_LOG}",
                )
            
            print("Remediation suggestion generated and ALERT attempted.")

if __name__ == "__main__":
    analyze_errors()

#!/bin/zsh
# Run by launchd at 07:15, 12:15 and 18:15 (see ~/Library/LaunchAgents/local.rent-comparables.daily.plist).
# The later runs only do anything if no successful update has happened yet today.
cd "$(dirname "$0")" || exit 1
echo "=== $(date '+%Y-%m-%d %H:%M') ==="
if [[ -f logs/last_success.json ]] && grep -q "\"at\": \"$(date '+%Y-%m-%d')" logs/last_success.json; then
  echo "Already updated successfully today; nothing to do."
  exit 0
fi
# The Mac often runs this the moment it wakes, before Wi-Fi is back: wait up to 15 minutes for a connection.
for i in {1..45}; do
  if curl -sfI --max-time 10 -A "Mozilla/5.0" https://www.openrent.co.uk/ >/dev/null 2>&1; then
    [[ $i -gt 1 ]] && echo "(connection up after $(( (i-1)*20 ))s)"
    break
  fi
  if [[ $i -eq 45 ]]; then
    echo "No internet connection after 15 minutes; giving up until the next scheduled run."
    osascript -e 'display notification "No internet connection; will retry later today." with title "Rent comparables: update skipped"' 2>/dev/null
    exit 2
  fi
  sleep 20
done
./.venv/bin/python -u tribunal_decisions.py || echo "(tribunal refresh failed, continuing)"
./.venv/bin/python -u openrent_comps.py daily || { echo "(daily update failed; outputs not rebuilt)"; exit 2; }
# Off-machine copy of the database, saved listing pages and evidence (iCloud Drive); notifies if it fails.
./.venv/bin/python -u backup.py || echo "(backup failed; see above)"
# Rebuild the dashboard so it shows this backup (it was built before the backup ran).
./.venv/bin/python -u dashboard.py >/dev/null || echo "(dashboard not rebuilt after backup)"
# The public showcase page is no longer updated daily (2026-12-06); publish it by hand when wanted:
#   .venv/bin/python public_site.py --deploy

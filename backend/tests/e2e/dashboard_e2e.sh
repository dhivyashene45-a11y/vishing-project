#!/bin/bash
# Dashboard end-to-end test against the in-memory test backend (tests/e2e/fake_backend.py): no real data, no mail.
# Starts the backend (port 8011) and PHP's built-in server (port 8090), runs the checks, stops both.
#
#   bash tests/e2e/dashboard_e2e.sh <output folder>        (from backend/; needs PHP, default C:/xampp/php/php.exe)
#
# Each line: OK|FAIL <test case> <check>. Pages and downloads are kept in the output folder as evidence.
set -u
cd "$(dirname "$0")/../.."
OUT=$(realpath -m "${1:-e2e_out}"); mkdir -p "$OUT"
PHP=${PHP:-C:/xampp/php/php.exe}
PY=${PY:-../venv/Scripts/python.exe}
B=http://127.0.0.1:8011/api/v1
W=http://127.0.0.1:8090
J=$OUT/cookies.txt; MAIL=$OUT/mail.txt; rm -f "$J" "$MAIL"
FAILS=0; N=0
ok() { N=$((N+1)); echo "OK   $1"; }
bad() { N=$((N+1)); FAILS=$((FAILS+1)); echo "FAIL $1"; }
check() { if eval "$2"; then ok "$1"; else bad "$1"; fi; }
csrf() { grep -o 'name="csrf" value="[0-9a-f]*"' "$1" | head -1 | sed 's/.*value="//;s/"//'; }
page() { curl -s -b "$J" -c "$J" "$W/$1" -o "$OUT/$2"; grep -q -i "Fatal error\|Warning:\|Notice:\|Deprecated:" "$OUT/$2" && bad "$1 has PHP errors" || true; }
post() { curl -s -b "$J" -c "$J" -o "$OUT/$1" -w "%{http_code} %{redirect_url}" "${@:2}"; }

PYTHONIOENCODING=utf-8 "$PY" tests/e2e/fake_backend.py "$MAIL" > "$OUT/backend.log" 2>&1 & BPID=$!
VS_BACKEND_URL=http://127.0.0.1:8011 "$PHP" -S 127.0.0.1:8090 -t ../web-interface > "$OUT/php.log" 2>&1 & WPID=$!
trap 'kill $BPID $WPID 2>/dev/null' EXIT
for i in $(seq 240); do curl -s -o /dev/null "$B/investigator/mfa-mode" && break; sleep 0.5; done
curl -s -o /dev/null "$B/investigator/mfa-mode" || { echo "FAIL backend did not start (see $OUT/backend.log)"; exit 1; }

# ---- TC01 investigator login: password + emailed code
page login.php login0.html
check "TC01 login page offers the email-code step" 'grep -q "emailed to the investigator mailbox" "$OUT/login0.html"'
R=$(post login1.html -d "step=password&email=investigator@lab.test&password=wrong" "$W/login.php")
check "TC02 wrong password refused, no code mailed" '[ ! -f "$MAIL" ] && grep -q -i "invalid\|wrong\|refused\|credentials" "$OUT/login1.html"'
R=$(post login2.html -d "step=password&email=investigator@lab.test&password=right" "$W/login.php")
check "TC01 right password -> code mailed to INVESTIGATOR_EMAIL" 'grep -q "^investigator@lab.test |" "$MAIL" && grep -q "A 6-digit code was sent" "$OUT/login2.html"'
CODE=$(sed 's/.*| //' "$MAIL" | grep -o '\b[0-9]\{6\}\b' | head -1)
WRONG=$(printf '%06d' $(( (10#$CODE + 1) % 1000000 )))
R=$(post login3.html -d "step=code&code=$WRONG" "$W/login.php")
check "TC02 wrong email code refused" 'grep -q -i "wrong code\|not accepted" "$OUT/login3.html"'
R=$(post login4.html -d "step=code&code=$CODE" "$W/login.php")
check "TC01 right email code -> logged in" '[ "${R%% *}" = 302 ]'

# ---- TC11 sharing / consent (app side through the backend) and the request page
curl -s -X POST "$B/sharing" -H "Authorization: Bearer good:alice" -H "Content-Type: application/json" -d '{"granted":true}' > "$OUT/share.json"
check "TC11 user shares -> request pending" 'grep -q "\"decision\":\"pending\"" "$OUT/share.json"'
page permissions.php perm.html
check "TC11 pending request listed for the investigator" 'grep -q "alice@x.org" "$OUT/perm.html"'
T=$(csrf "$OUT/perm.html")
curl -s -b "$J" -c "$J" -o /dev/null -d "csrf=$T&doc_id=alice&action=accept" "$W/permissions.php"
curl -s "$B/sharing" -H "Authorization: Bearer good:alice" > "$OUT/share2.json"
check "TC11 user sees the request accepted" 'grep -q "\"decision\":\"accepted\"" "$OUT/share2.json"'

# ---- TC12 dashboard pages
page calls.php calls.html
check "TC12 call list with verdict and MYT/UTC times" 'grep -q "AI likely" "$OUT/calls.html" && grep -q "MYT (" "$OUT/calls.html"'
page "calls.php?refresh=1" calls_refresh.html
check "TC12 Refresh button reloads the list with fresh data" 'grep -q "Refresh data" "$OUT/calls.html" && grep -q "AI likely" "$OUT/calls_refresh.html"'
page "calls.php?number=0123&verdict=AI+likely&min_risk=50&from=2026-12-07&to=2026-12-07" f.html
check "TC12 call filters (number, verdict, risk, date)" '[ "$(grep -c "forensics.php?id=" "$OUT/f.html")" = 1 ]'
page "forensics.php?id=voip_c1_alice" an.html
for w in scoreChart "Window scores" "Call timeline" "pre-call risk" "temporal occlusion" "0.0986" "wav2vec2-base-asv-ft-v4" "Packet loss"; do
  check "TC12 analysis page shows: $w" 'grep -q "$w" "$OUT/an.html"'; done
for p in index.php cases.php audit.php model_status.php report.php settings.php; do
  page $p "p_$p.html"; check "TC12 $p loads (HTTP 200, no PHP error)" '[ -s "$OUT/p_$p.html" ] && grep -q "</html>" "$OUT/p_$p.html"'; done
check "TC12 model status per channel" 'grep -q "voip channel" "$OUT/p_model_status.php.html"'

# ---- TC13 include test data switch
check "TC13 test account shown by default" 'grep -q "testuser01@vs-test.invalid\|+447700900201" "$OUT/calls.html"'
T=$(csrf "$OUT/calls.html")
R=$(post sw.html -d "csrf=$T&include_test=0&back=calls.php" "$W/test_data.php")
page calls.php calls_notest.html
check "TC13 switch off hides test accounts, keeps real ones" '! grep -q "testuser01@vs-test.invalid\|+447700900201" "$OUT/calls_notest.html" && grep -q "AI likely" "$OUT/calls_notest.html"'
R=$(post sw2.html -d "csrf=$T&include_test=1&back=https://evil.example/x.php" "$W/test_data.php")
check "TC13 switch refuses an outside redirect" '[ "${R#* }" = "$W/index.php" ]'

# ---- TC14-TC16 case, hash verify, custody, audit, exports
T=$(csrf "$OUT/an.html")
LOC=$(curl -s -b "$J" -c "$J" -o /dev/null -w "%{redirect_url}" -d "csrf=$T&do=open_case&call_log_id=voip_c1_alice&title=Bank+scam" "$W/forensics.php")
CASE=$(echo "$LOC" | sed 's/.*id=//')
check "TC14 case opened from the analysis page ($CASE)" '[ -n "$CASE" ]'
page "case.php?id=$CASE" case.html
for w in "Bank scam" "SHA-256 at acquisition" "Consent record" "Chain of custody" "evidence acquired" "intact"; do
  check "TC14 case page shows: $w" 'grep -q "$w" "$OUT/case.html"'; done
T=$(csrf "$OUT/case.html")
EV=$(grep -o "name=\"evidence_id\" value=\"[^\"]*\"" "$OUT/case.html" | head -1 | sed 's/.*value="//;s/"//')
curl -s -b "$J" -c "$J" -o /dev/null -d "csrf=$T&do=verify&case_id=$CASE&evidence_id=$EV" "$W/case.php"
page "case.php?id=$CASE" case2.html
check "TC15 hash verify: MATCH" 'grep -q "Hash check: MATCH" "$OUT/case2.html"'
curl -s -b "$J" -c "$J" -o /dev/null -d "csrf=$T&do=note&case_id=$CASE&text=Called+the+bank" "$W/case.php"
curl -s -b "$J" -c "$J" -o /dev/null -d "csrf=$T&do=status&case_id=$CASE&status=under+review" "$W/case.php"
curl -s -b "$J" -c "$J" -o /dev/null -d "csrf=$T&do=evidence&case_id=$CASE&call_log_id=sim_1" "$W/case.php"
page "case.php?id=$CASE" case3.html
check "TC14 note, status change and SIM evidence added" 'grep -q "Called the bank" "$OUT/case3.html" && grep -q "under review" "$OUT/case3.html" && grep -q -- "-E02" "$OUT/case3.html"'
curl -s -b "$J" -c "$J" -o /dev/null -d "csrf=bad&do=note&case_id=$CASE&text=x" "$W/case.php"
page "case.php?id=$CASE" case4.html
check "TC14 forged form (bad CSRF) refused" 'grep -q "form has expired" "$OUT/case4.html"'
page "custody_log.php?id=$CASE" cust.html
for w in "case opened" "evidence acquired" "hash verified" "status changed" "note added" "intact"; do
  check "TC16 custody log: $w" 'grep -q "$w" "$OUT/cust.html"'; done
# ---- TC21 investigator blocklist: block from the case, list, app download, custody + audit, unblock
NUM=$(grep -o 'name="number" value="[^"]*"' "$OUT/an.html" | head -1 | sed 's/.*value="//;s/"//')
page "case.php?id=$CASE" case5.html
check "TC21 call and case pages offer Block number ($NUM)" '[ -n "$NUM" ] && grep -q "Block number" "$OUT/case5.html"'
T=$(csrf "$OUT/case5.html")
R=$(post blk.html -d "csrf=$T&do=block&reason=Impersonates+a+bank&case_id=$CASE&review_date=2099-01-01&back_page=case&back_id=$CASE" --data-urlencode "number=$NUM" "$W/blocklist.php")
check "TC21 block from the case page returns to the case" '[ "${R#* }" = "$W/case.php?id=$CASE" ]'
page blocklist.php bl.html
check "TC21 blocklist shows number, reason, case, investigator, review date" 'grep -q -- "$NUM" "$OUT/bl.html" && grep -q "Impersonates a bank" "$OUT/bl.html" && grep -q "$CASE" "$OUT/bl.html" && grep -q "investigator@lab.test" "$OUT/bl.html" && grep -q "2099-01-01" "$OUT/bl.html"'
curl -s "$B/numbers/flagged" -H "Authorization: Bearer good:alice" > "$OUT/flagged.json"
check "TC21 app download: number and case ID, no reason" 'grep -q "$CASE" "$OUT/flagged.json" && ! grep -q "Impersonates" "$OUT/flagged.json"'
T=$(csrf "$OUT/bl.html")
post unblk.html -d "csrf=$T&do=unblock&reason=Number+reassigned" --data-urlencode "number=$NUM" "$W/blocklist.php" > /dev/null
page blocklist.php bl2.html
check "TC21 unblock removes it from the list" 'grep -q "No blocked numbers" "$OUT/bl2.html"'
page "custody_log.php?id=$CASE" cust2.html
check "TC21 case custody log: number blocked and unblocked" 'grep -q "number blocked" "$OUT/cust2.html" && grep -q "number unblocked" "$OUT/cust2.html"'
page audit.php audit.html
check "TC21 audit trail: number blocked and unblocked" 'grep -q "number blocked" "$OUT/audit.html" && grep -q "number unblocked" "$OUT/audit.html"'
for w in ">login<" "login code sent" "login failed" "request accepted" "view call" "case opened" "verify hash"; do
  check "TC16 audit trail: $w" 'grep -q "$w" "$OUT/audit.html"'; done
curl -s -b "$J" -D "$OUT/pdf.h" -o "$OUT/report.pdf" "$W/api/export_pdf.php?id=$CASE"
check "TC17 PDF case report with SHA-256 header" 'head -c4 "$OUT/report.pdf" | grep -q "%PDF" && grep -qi "X-Report-Sha256" "$OUT/pdf.h"'
curl -s -b "$J" -o "$OUT/case.zip" "$W/api/export_custody.php?id=$CASE"
curl -s -b "$J" -o "$OUT/calls.zip" "$W/api/export_logs.php"
for z in case.zip calls.zip; do check "TC17 $z export is a ZIP" 'head -c2 "$OUT/$z" | grep -q PK'; done

# ---- TC22 real-time dashboard: live.js asks changes.php every 20 s (backend memory, no Firestore read)
check "TC22 dashboard pages load live.js" 'grep -q "live.js" "$OUT/calls.html" && grep -q "data-live-content" "$OUT/calls.html"'
R=$(curl -s -o /dev/null -w "%{http_code}" "$W/changes.php")
check "TC22 change check refused without a login" '[ "$R" = 401 ]'
curl -s -b "$J" "$W/changes.php?since=-1" > "$OUT/changes0.json"
S0=$(grep -o '"seq":[0-9]*' "$OUT/changes0.json" | grep -o '[0-9]*$')
curl -s -X POST -o /dev/null "http://127.0.0.1:8011/e2e/live/calls?delay=0.2"
sleep 1
curl -s -b "$J" "$W/changes.php?since=$S0" > "$OUT/changes1.json"
check "TC22 a change reaches the dashboard, without call data" 'grep -q "\"topics\":\[\"calls\"\]" "$OUT/changes1.json" && ! grep -q "+60\|@" "$OUT/changes1.json"'
# php -S serves one request at a time: the live check must be short so pages never wait behind it
LT=$(curl -s -b "$J" -o /dev/null -w "%{time_total}" "$W/changes.php?since=$S0")
PT=$(curl -s -b "$J" -o /dev/null -w "%{time_total}" "$W/calls.php")
check "TC22 live check is short (${LT} s) and a page right after it loads (${PT} s)" 'awk "BEGIN{exit !($LT < 1 && $PT < 3)}"'
[ -e ../web-interface/events.php ] && bad "TC22 events.php (long-lived stream) still exists" || ok "TC22 no long-lived stream on the PHP server"

# ---- TC18 Firestore quota used up (RESOURCE_EXHAUSTED)
curl -s -X POST -o /dev/null "http://127.0.0.1:8011/e2e/quota/1"
page calls.php quota.html
curl -s -o "$OUT/quota_app.txt" -w "%{http_code}" "$B/sharing" -H "Authorization: Bearer good:alice" > "$OUT/quota_app_status.txt"
curl -s -X POST -o /dev/null "http://127.0.0.1:8011/e2e/quota/0"
echo "dashboard message: $(grep -o 'backend refused[^<]*\|[^>]*[Qq]uota[^<]*' "$OUT/quota.html" | head -1)" > "$OUT/quota_evidence.txt"
echo "app API: HTTP $(cat "$OUT/quota_app_status.txt") $(head -c 200 "$OUT/quota_app.txt")" >> "$OUT/quota_evidence.txt"
check "TC18 dashboard names the quota problem" 'grep -q -i "quota" "$OUT/quota.html"'
check "TC18 app API names the quota problem" 'grep -q -i "quota" "$OUT/quota_app.txt"'
page calls.php after_quota.html
check "TC18 dashboard works again after the quota resets" 'grep -q "AI likely" "$OUT/after_quota.html"'

# ---- TC11 consent withdrawn: access stops
curl -s -X POST "$B/sharing" -H "Authorization: Bearer good:alice" -H "Content-Type: application/json" -d '{"granted":false}' > /dev/null
page "case.php?id=$CASE" case5.html
check "TC11 withdrawn consent blocks the case" 'grep -q "withdrawn consent" "$OUT/case5.html"'
R=$(curl -s -b "$J" -o /dev/null -w "%{http_code}" "$W/logout.php")
check "TC01 logout" '[ "$R" = 302 ]'
echo "CASE=$CASE CHECKS=$N FAILS=$FAILS"

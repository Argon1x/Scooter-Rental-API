#!/usr/bin/env bash
set -euo pipefail

BASE_URL="${BASE_URL:-http://127.0.0.1:8080}"
ADMIN_LOGIN="${ADMIN_LOGIN:?Укажите логин тестового администратора}"
ADMIN_PASSWORD="${ADMIN_PASSWORD:?Укажите пароль тестового администратора}"

case "$BASE_URL" in
    http://127.0.0.1:*|http://localhost:*|https://*) ;;
    *) echo "Для HTTP Basic нужен localhost или HTTPS." >&2; exit 1 ;;
esac

result=$(mktemp)
trap 'rm -f "$result"' EXIT
scenario=$(python3 -c 'import secrets; print(secrets.token_hex(4))')
password=$(python3 -c 'import secrets; print(secrets.token_urlsafe(24))')
a="test-a-$scenario"
b="test-b-$scenario"

expect() {
    local expected="$1" method="$2" uri="$3" login="${4:-}" secret="${5:-}" data="${6:-}"
    local args=(-sS --max-time 20 -X "$method" -o "$result" -w "%{http_code}")
    if [[ -n "$login" ]]; then args+=(--user "$login:$secret"); fi
    if [[ -n "$data" ]]; then args+=(-H "Content-Type: application/json" -d "$data"); fi
    local actual
    actual=$(curl "${args[@]}" "$BASE_URL$uri")
    if [[ "$actual" != "$expected" ]]; then
        printf '%s %s: ожидался %s, получен %s\n' "$method" "$uri" "$expected" "$actual" >&2
        cat "$result" >&2
        exit 1
    fi
    printf '%s %s %s\n' "$actual" "$method" "$uri"
}

json_id() {
    python3 -c 'import json,sys; print(json.load(sys.stdin)["id"])' <"$result"
}

expect 200 GET /ping
expect 200 GET /
expect 401 GET /api/users/me
expect 401 GET /api/scooters
expect 401 GET /api/rentals
expect 200 POST /api/auth/login "$ADMIN_LOGIN" "$ADMIN_PASSWORD"
expect 400 POST /api/users "" "" "{\"name\":\"Проверка\",\"login\":\"$a\",\"password\":\"$password\",\"role\":\"admin\"}"
expect 201 POST /api/users "" "" "{\"name\":\"Анна\",\"login\":\"$a\",\"password\":\"$password\"}"
aid=$(json_id)
expect 201 POST /api/users "" "" "{\"name\":\"Борис\",\"login\":\"$b\",\"password\":\"$password\"}"
bid=$(json_id)
expect 409 POST /api/users "" "" "{\"name\":\"Другой\",\"login\":\"$a\",\"password\":\"$password\"}"
expect 401 POST /api/auth/login "$a" "wrong-demo-password"
expect 200 GET /api/users/me "$a" "$password"
expect 403 GET /api/users "$a" "$password"
expect 200 GET /api/users "$ADMIN_LOGIN" "$ADMIN_PASSWORD"
expect 403 GET "/api/users/$aid" "$b" "$password"
expect 403 PUT "/api/users/$aid" "$b" "$password" '{"name":"Другое имя"}'
expect 403 DELETE "/api/users/$aid" "$b" "$password"
expect 400 PUT "/api/users/$aid" "$a" "$password" '{"role":"admin","name":"Другое имя"}'
expect 400 PUT "/api/users/$aid" "$a" "$password" '{"user_type":null,"name":"Другое имя"}'
expect 200 GET "/api/users/$aid" "$a" "$password"
python3 -c 'import json,sys; u=json.load(sys.stdin); assert (u["name"],u["role"])==("Анна","user")' <"$result"
expect 403 POST /api/scooters "$a" "$password" '{"model":"Max","charge_level":30}'
expect 201 POST /api/scooters "$ADMIN_LOGIN" "$ADMIN_PASSWORD" "{\"model\":\"Test Max $scenario\",\"charge_level\":30}"
sid=$(json_id)
scooter="/api/scooters/$sid"
expect 403 PUT "$scooter" "$a" "$password" '{"charge_level":50}'
expect 403 DELETE "$scooter" "$a" "$password"
expect 403 POST "$scooter/charge" "$a" "$password" '{"amount":50}'
expect 403 POST "$scooter/rent" "$a" "$password" "{\"user_id\":$bid}"
expect 200 POST "$scooter/rent" "$a" "$password" '{}'
expect 200 GET "$scooter" "$b" "$password"
python3 -c 'import json,sys; s=json.load(sys.stdin); assert s["status"]=="rented" and s["current_user"] is None and s["current_user_id"] is None' <"$result"
expect 403 POST "$scooter/return" "$b" "$password" '{"battery_used":15}'
expect 409 PUT "$scooter" "$ADMIN_LOGIN" "$ADMIN_PASSWORD" '{"charge_level":8,"model":"Другая модель"}'
expect 422 DELETE "$scooter" "$ADMIN_LOGIN" "$ADMIN_PASSWORD"
expect 422 DELETE "/api/users/$aid" "$a" "$password"
expect 200 GET /api/rentals "$b" "$password"
python3 -c 'import json,sys; assert not json.load(sys.stdin)' <"$result"
expect 200 GET /api/rentals "$a" "$password"
rid=$(python3 -c 'import json,sys; r,=json.load(sys.stdin); assert r["status"]=="active"; print(r["id"])' <"$result")
expect 200 POST "$scooter/return" "$a" "$password" '{"battery_used":11}'
python3 -c 'import json,sys; s=json.load(sys.stdin)["scooter"]; assert (s["charge_level"],s["status"])==(19,"maintenance")' <"$result"
expect 200 POST "$scooter/charge" "$ADMIN_LOGIN" "$ADMIN_PASSWORD" '{"amount":1}'
python3 -c 'import json,sys; s=json.load(sys.stdin)["scooter"]; assert (s["charge_level"],s["status"])==(20,"available")' <"$result"
expect 200 DELETE "$scooter" "$ADMIN_LOGIN" "$ADMIN_PASSWORD"
expect 200 DELETE "/api/users/$aid" "$a" "$password"
expect 200 DELETE "/api/users/$bid" "$b" "$password"
expect 401 GET /api/users/me "$a" "$password"
expect 200 GET /api/rentals "$ADMIN_LOGIN" "$ADMIN_PASSWORD"
python3 -c 'import json,sys; rows=json.load(sys.stdin); r=next(r for r in rows if r["id"]==int(sys.argv[1])); assert (r["user_id"],r["scooter_id"],r["user_name"],r["scooter_model"],r["status"],r["battery_used"])==(None,None,"Анна","Test Max "+sys.argv[2],"completed",11)' "$rid" "$scenario" <"$result"
echo "Все сценарии пройдены."

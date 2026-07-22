# Admin vs User API Separation

The espresso-access-controller provides **role-based endpoints** for security isolation:

## User API (No Authentication Required for Card Auth)

Users insert smartcard → system authenticates card → session activated.

```
POST   /api/authenticate          - Authenticate with smartcard
POST   /api/session/start          - Start espresso session (180/300 seconds)
POST   /api/session/stop           - Stop session and turn off relay
GET    /api/status                 - Get current state (card present, power active, time remaining)
```

**Access:** Open endpoints (protected by physical card requirement + certificate validation)

---

## Admin API (Bearer Token Required)

Admin tasks require API token header: `Authorization: Bearer <admin-token>`

### Certificate Management

```
POST   /api/admin/certificates/issue   - Issue new smartcard certificate from Step-CA
       Request: { "common_name": "user", "duration_hours": 8760 }
       Response: { "certificate": "PEM", "ca_cert": "PEM" }
```

### Smartcard Inspection

```
GET    /api/admin/smartcard/info       - Inspect connected card (ATR, type, memory, etc.)
       Response: { "card_present": bool, "atr": "HEX", "card_type": "SLE4442", ... }
```

**Access:** Requires token authentication. Token validated in every request.

---

## Configuration

### Admin Token (Strongly Required)

```toml
[admin]
api_token = "strong-token-here-change-in-production"
```

**Generation:**
```bash
openssl rand -hex 32  # Generate random 32-byte token
```

**Storage:**
- File permissions: `/etc/espresso-controller/config.toml` 640 (root:espressoctl)
- Never commit to git
- Never log or expose in error messages

### Token Validation Flow

```
Client sends:
    GET /api/admin/smartcard/info
    Headers: Authorization: Bearer <user-token>

Server:
    1. Extract "Bearer " prefix
    2. Compare token with config.admin.api_token
    3. If mismatch → 403 Forbidden
    4. If missing → 401 Unauthorized
```

---

## Security Considerations

✅ **What's Protected:**
- Admin endpoints require valid token
- Token never transmitted in URL or body (always header)
- Token never logged by controller
- Endpoints run as unprivileged `espressoctl` user
- Systemd hardening applied to service

✅ **Production Hardening:**
- Use strong random token (32+ bytes)
- Rotate token regularly
- Restrict network access (local-only or VPN)
- Use HTTPS in production (place in reverse proxy)
- Monitor for suspicious admin API calls
- Log admin activities to audit trail

⚠️ **Token Compromise:**
- If token exposed: rotate immediately via config + systemctl restart
- No immediate action needed on cards (token only protects API)
- Cards remain secure (certificates signed by CA, private key on server)

---

## Future Admin Roles

Current implementation:
- Single admin token (all-or-nothing access)

Planned (future):
- Role-based access control (RBAC)
- Multiple admin accounts with permissions:
  - Certificate issuer (can issue certs)
  - Card inspector (can inspect, cannot issue)
  - System admin (full access)
- Audit logging for admin actions
- Admin dashboard UI

---

## Testing Admin Endpoints

### Issue Certificate
```bash
curl -X POST http://127.0.0.1:8080/api/admin/certificates/issue \
  -H "Authorization: Bearer admin-token" \
  -H "Content-Type: application/json" \
  -d '{
    "common_name": "alice@espresso",
    "duration_hours": 8760
  }'
```

### Inspect Smartcard
```bash
curl -X GET http://127.0.0.1:8080/api/admin/smartcard/info \
  -H "Authorization: Bearer admin-token"
```

### Invalid Token (should fail)
```bash
curl -X GET http://127.0.0.1:8080/api/admin/smartcard/info \
  -H "Authorization: Bearer wrong-token"
# Response: 403 Forbidden
```

---

## Token Rotation Procedure

1. Generate new token:
   ```bash
   NEW_TOKEN=$(openssl rand -hex 32)
   ```

2. Update config:
   ```bash
   sudo sed -i "s/api_token = .*/api_token = \"$NEW_TOKEN\"/" /etc/espresso-controller/config.toml
   ```

3. Restart service:
   ```bash
   sudo systemctl restart espresso-controller
   ```

4. Test with new token:
   ```bash
   curl http://127.0.0.1:8080/api/admin/smartcard/info -H "Authorization: Bearer $NEW_TOKEN"
   ```

5. Old token immediately invalid (no caching)

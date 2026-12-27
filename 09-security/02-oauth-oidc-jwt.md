# OAuth, OIDC, and JWT

## Motivation

An app wants to read your calendar. Giving it your password would give it
everything, forever, with no way to withdraw access from that app alone.
**OAuth 2.0** lets you grant limited, revocable access without sharing the
password. **OpenID Connect (OIDC)** adds login on top. **JWT** is a token
format both often use. The three are frequently confused, and the
confusion produces real vulnerabilities.

## Intuition

OAuth is a valet key: it starts the car but doesn't open the glovebox.
OIDC is the valet company also telling you, with a signed note, who the
driver is. A JWT is the tamper-evident paper such notes are written on —
readable by anyone who holds it.

## Deep explanation

### Roles and the authorization code flow

The **resource owner** (user) lets a **client** (app) call a **resource
server** (API), with tokens issued by an **authorization server**. The
recommended flow is authorization code with **PKCE**:

<a id="fig-oauth-code-pkce"></a>
**Figure 9.2.1: authorization code flow with PKCE — the code is useless without the verifier**

```mermaid
sequenceDiagram
    participant U as User browser
    participant C as Client
    participant A as Authorization server
    participant R as Resource server
    C->>U: redirect with S256(verifier) challenge, state, nonce, scope=openid and API scopes
    U->>A: log in and consent
    A->>U: redirect back with code
    U->>C: code and state
    C->>A: code plus verifier
    A-->>C: access token, refresh token, ID token
    C->>R: access token
```

The challenge is `BASE64URL(SHA256(code_verifier))`, sent with
`code_challenge_method=S256`. The authorization server recomputes it from
the verifier at the token exchange. Do not use the `plain` method, which
sends the verifier itself as the challenge.

The client checks `state` against what it sent, and the server matches
redirect URIs exactly. For service-to-service calls there is no user, so
the **client credentials** grant is used. The implicit and password grants
are obsolete.

### OAuth is not authentication

An access token says what the bearer may do at an API. It is not proof of
who is using your app; a token issued to another app could be replayed.
OIDC adds an **ID token** addressed to the client, with a `nonce` tying it
to the login request: the client must reject a token whose `nonce` is missing
or differs from the one it sent. The client consumes the ID token; APIs consume
access tokens.

### JWT

A signed JWT is three base64url parts: header, payload, signature. It is
**not encrypted**.

<a id="fig-jwt-claims"></a>
**Example 9.2.1: JSON — a decoded access token payload**

```json
{
  "iss": "https://auth.example.com",
  "sub": "u-4812",
  "aud": "https://api.example.com",
  "scope": "invoices:read",
  "iat": 1773480000,
  "exp": 1773480600
}
```

A verifier must pin the accepted algorithms (never `none`, and never let
the header switch an asymmetric key into an HMAC secret), verify the
signature against the issuer's published keys (JWKS, selected by `kid`),
and check `iss`, `aud`, `exp` and, if present, `nbf`. Use a maintained
library.

### Lifetime and revocation

A self-contained token stays valid until it expires. The usual design is a
short-lived access token and a long-lived **refresh token** that is stored
carefully, rotated on each use, and revoked as a family if an old one
reappears. Where revocation must be immediate, use opaque tokens with
introspection, or a denylist; a resource server that caches the answer keeps
accepting a revoked token until the cache expires or is invalidated.

<a id="fig-refresh-rotation"></a>
**Figure 9.2.2: refresh token rotation can expose theft when a used token reappears**

```mermaid
flowchart TD
    R1["Refresh token 1"] -->|"use"| R2["Refresh token 2"]
    R1 -->|"used again"| Alarm["Reuse detected:<br/>revoke the whole family"]
```

Rotation is not a guarantee. Reuse shows up only if both the thief and the
real client present tokens from the family, and access tokens already issued
stay valid until they expire.

Browser apps are exposed to script injection; keeping tokens on a
backend-for-frontend and giving the browser only a session cookie avoids
holding them in JavaScript. Browsers send cookies automatically, so the
backend-for-frontend must also defend against cross-site request forgery
(CSRF): `SameSite` plus a CSRF token, or a required custom header with a
strict CORS policy. Neither stops injected script from making requests
through it while the page is open. **Sender-constrained** tokens (mTLS-bound
or DPoP) make a stolen token useless without the client's key.

## Tradeoffs

| Decision | Gains | Costs |
|---|---|---|
| JWT access token | No central lookup | Revocation delayed |
| Opaque token | Instant revocation, no data leak | Introspection traffic |
| Short lifetime | Small theft window | More refreshes |
| Backend-for-frontend | Tokens kept out of the browser | Extra component |

## When you would NOT reach for them

A single server-rendered application with its own users needs a session
cookie, not OAuth. Do not build an authorization server yourself when a
maintained product will do. And JWTs make poor sessions if you need logout
to take effect at once.

## Common Interview Questions

- How do OAuth and OIDC differ?
- What does PKCE protect against?
- How do you validate a JWT?
- How do you revoke one?

## Staff-level Follow-ups

- "Design single sign-on for web, mobile, and a command line tool."
- "A signing key leaked. What happens in the next hour?"
- "Service A calls B calls C for a user. What token does C see, and why?"
  (Consider token exchange with a narrower audience.)
- "Sessions must end within a minute of an employee leaving."

## Common Mistakes

- Using an access token as proof of login.
- Skipping audience checks.
- Putting secrets or personal data in a JWT payload.
- Embedding a client secret in a mobile app.
- Never rotating signing keys.

## Red Flags

- Believes JWTs are encrypted.
- Cannot explain why the code flow has two steps.
- Has no answer on revocation.

## Key Takeaways

- OAuth delegates access; OIDC authenticates.
- Use code flow with PKCE.
- Validate algorithm, signature, issuer, audience, and expiry.
- Short lifetimes and rotation limit the damage of theft.

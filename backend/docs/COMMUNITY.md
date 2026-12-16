# Share learning materials with another installation

A learner can use the installed lessons without an account or a network connection. Use **Community** in the School app when someone invites you to download a grade pack. A pack contains the selected grade's four subject lessons and may include an activity written by the person who created the invitation.

## Receive a pack

1. Open **Community** on your own installation. Paste the invitation you received privately.
2. Check the sender's address and choose the download action. Your browser contacts that installation directly. The sender needs to keep their app and its HTTPS address online during the download.
3. Read the saved lessons from your local library, including when disconnected. Removing a saved pack clears that browser's copy.

## Host a pack

1. Start your local installation and sign in to the School app with your local administrator account. Open **Community**.
2. To share over the internet, set up a reachable HTTPS address for the materials endpoint using the instructions below. For a trial with two installations on the same computer, use the sender's loopback address and port.
3. Enter that address, choose the grades, and give the invitation a private label. You can also write a short public activity for recipients of this invitation. Use original material you have permission to share and leave personal information out of the activity.
4. Create the invitation. Copy it and send it privately to your intended recipient. A separate invitation per person or group lets you revoke their access independently.
5. Revoke an invitation from the same administrator account to stop further downloads. Invitations expire after seven days. Anyone with a copy of a valid invitation can download its selected material. Revocation and expiry apply to future downloads. Recipients retain copies they already saved.

Only the selected teaching content crosses between installations. School accounts, progress, private invitation labels, and permission management stay with the sender. Each recipient initiates each download. The app keeps no directory of peers.

## Give the materials endpoint an HTTPS address

The launcher listens on loopback. The optional [Caddy configuration](../deploy/community.Caddyfile) forwards GET and OPTIONS on the exact materials path to that address. The public hostname returns 404 for other routes, including login, invitation management and student records. Use a dedicated hostname for each sharing installation.

On a computer with Caddy installed and a domain you control, point the domain's DNS at the computer and make ports 80 and 443 reachable to Caddy. Keep the application port bound to loopback. From the extracted YOG Universe directory, substitute your hostname and run:

```sh
export YOG_PEER_DOMAIN=lessons.example.org
caddy validate --config backend/deploy/community.Caddyfile --adapter caddyfile
caddy run --config backend/deploy/community.Caddyfile --adapter caddyfile
```

Caddy obtains the HTTPS certificate. A sender who uses a different local application port can set `YOG_LOCAL_PORT` before starting Caddy. In the School app's invitation form, enter the HTTPS origin, such as `https://lessons.example.org`. If your organization already operates a private HTTPS gateway, its operator can apply the same exact-path rule and grant network access to the invited peers. [Caddy's HTTPS requirements](https://caddyserver.com/docs/automatic-https), [request matching](https://caddyserver.com/docs/caddyfile/matchers) and [reverse proxy settings](https://caddyserver.com/docs/caddyfile/directives/reverse_proxy)

Check the public address from a recipient device. Opening `/v1/community/materials` directly should require a current invitation (HTTP 401). Opening `/v1/auth/me` or `/k12/` through the gateway should return HTTP 404. Stop the gateway when you finish hosting. The local app keeps working.

# Descope setup for SAHAKARYA

SAHAKARYA uses Descope for sign-in and user invitations. Its backend still owns SAHAKARYA accounts, workspaces, roles, and invitation records. After a successful Descope sign-in, the API validates the Descope session and issues the existing `sahakarya_session` cookie.

## 1. Configure sign-in and Google

1. In the Descope Console, open the SAHAKARYA project and open the `sign-up-or-in` flow.
2. Add a **Sign Up or In / OAuth** action for Google. Add the email/password, email OTP, or passkey methods you want teammates to use.
3. In the project’s OAuth provider settings, configure Google. For production, use your own Google OAuth client and copy the exact redirect URI shown by Descope into the Google Cloud OAuth client. Store the Google client ID and secret in Descope, not in Render or Cloudflare.
4. Allow `https://sahakarya.pages.dev` as an application origin in Descope. Add your local Vite origin only if you will test locally.
5. Test that Google sign-in both logs in an existing user and signs up a new user through the `sign-up-or-in` flow.

The built-in Google test provider is useful while setting up. For production, connect a Google OAuth client you control.

## 2. Configure invitation emails

1. In the Descope project settings, open **Sign Ups and User Invitations**.
2. Select and test an email connector and an invitation template. Include `{{inviteUrl}}` as the invitation link in the template.
3. Set the invitation expiration to seven days to match SAHAKARYA’s workspace invitation expiry.
4. The API supplies `inviteUrl` with the one-time SAHAKARYA link. When the teammate opens it and signs in with the invited email, the API accepts the workspace invitation and takes them to that workspace.
5. To let an invitee enter directly from the email without choosing Google on the sign-in screen, optionally enable **Add a Magic Link token to the Invitation Link** and configure the `sign-up-or-in` flow to verify that token. Test the resulting email link before relying on it.

Descope sends user invitations to people who are new or still pending in Descope. An already active Descope user cannot be invited again through the Python SDK. For that case, they do not need the email link: they can open SAHAKARYA, sign in with the invited verified email, and the app will join them to matching pending workspaces automatically. A configured Resend, Brevo, or SMTP sender is also used as a delivery fallback; the owner can copy and share the one-time workspace link.

## 3. Add environment variables

Set these on the **Render API service**:

| Variable | Value |
| --- | --- |
| `DESCOPE_PROJECT_ID` | The project ID from the Descope Console |
| `DESCOPE_MANAGEMENT_KEY` | A server-side Descope management key scoped to user read and user invite operations |

Set this as a **Cloudflare Pages build environment variable**:

| Variable | Value |
| --- | --- |
| `VITE_DESCOPE_PROJECT_ID` | The same Descope project ID |

`VITE_DESCOPE_PROJECT_ID` is public configuration embedded in the frontend build. `DESCOPE_MANAGEMENT_KEY` is a secret: keep it only on the API service and never put it in a `VITE_` variable or in source control. Rebuild the Pages site after changing `VITE_DESCOPE_PROJECT_ID`.

The frontend and API must use the same Descope project. A mismatch prevents the API from validating the session.

## 4. Existing accounts and invite behavior

- Existing SAHAKARYA users keep their database IDs, workspaces, messages, documents, and roles. On first Descope sign-in, the API links the account by its verified email and stores the Descope user ID.
- The API only links a Descope identity when Descope confirms its email is verified.
- A new user who follows a workspace invite joins that workspace immediately after sign-in. SAHAKARYA does not create an extra personal workspace for that invited signup.
- Teammates can join either by opening the invitation link or by signing in to SAHAKARYA directly with the invited, verified email. Matching pending invitations are accepted automatically, so they do not have to open Gmail to join.
- Descope is the first choice for invitation email when both server variables are set. If Descope cannot send to an already active Descope user, configured `RESEND_API_KEY`, `BREVO_API_KEY`, or SMTP settings are fallback delivery options.

## 5. Check deployment status

1. Redeploy the Render API after setting its variables.
2. Rebuild and deploy Cloudflare Pages after setting `VITE_DESCOPE_PROJECT_ID`.
3. Open the site in a private browser window. The sign-in card should show the Descope flow instead of SAHAKARYA’s legacy password form.
4. Test Google sign-in with an existing account, then create a workspace invitation for a different email address. Open that invitation in a private window, sign in with the invited email, and confirm the browser lands in the invited workspace.

If the app still shows the legacy password form, Cloudflare Pages was built without `VITE_DESCOPE_PROJECT_ID`. If Descope sign-in completes but SAHAKARYA shows an API error, check the Render logs and confirm that both API variables use the same Descope project and that the management key can read users.

# Go live on Render

This puts the chatbot, tickets and agent workspace on one free Render service, and
connects VampGen's chat window to it. Keys go straight into Render, never into git
or a chat.

The button and menu names below were checked against each service's own docs on
December 27, 2026.

## 1. Get four things

**Groq API key.** Create one at [console.groq.com/keys](https://console.groq.com/keys).

**Database.** At [console.neon.tech](https://console.neon.tech):

1. Click **New Project**, name it, choose the region **AWS US East (Ohio)**, and click
   **Create project**.
2. Click **Connect**, leave **Connection pooling** on, and copy the connection string. It
   starts with `postgresql://`.

**Sender address.** At [app.brevo.com](https://app.brevo.com):

1. Open **Settings → Senders, Domains, IPs → Senders** and click **Add a sender**.
2. Enter a name and the address customers should reply to, and click **Save**.
3. Enter the 6-digit code that Brevo sends to that address, and click **Verify sender**.

**Brevo API key.** In Brevo:

1. Open **Settings → SMTP & API → API Keys & MCP** and click **Generate API key**.
2. Enter the verification code Brevo asks for, name the key, and choose no expiry.
   Otherwise emails stop when it expires.
3. Under **Access**, choose **Restricted** and set **Transactional email** to **All**. The
   service needs nothing else.
4. Copy the key before you close the window, because Brevo shows it only once. Leave the
   **MCP server API key** option off.

Use a new Neon project, not VampGen's database, so that support never has access to
orders or accounts.

## 2. Create the service

1. Open [this Render link](https://render.com/deploy?repo=https://github.com/Avan1sh/customer-support-triage-router)
   and sign in. It reads `render.yaml`. If the link doesn't work, click **New → Blueprint**
   in the Render Dashboard and **Connect** this repository.
2. Render asks for these values only now, while you create the Blueprint. Fill them in
   and click **Deploy Blueprint**:

   | Name | Value |
   |---|---|
   | `GROQ_API_KEY` | the Groq key |
   | `DATABASE_URL` | the Neon connection string, as copied |
   | `BREVO_API_KEY` | the Brevo key |
   | `EMAIL_FROM` | the verified sender |
   | `FIRST_AGENT_EMAIL` | the email you will sign in to the workspace with |
   | `FIRST_AGENT_PASSWORD` | a new password of at least 10 characters |

3. Wait for the first deploy, then open the service's address. You should see the
   workspace sign-in page, and your email and password should work.
4. Delete `FIRST_AGENT_PASSWORD` from the service's **Environment** page. It is only
   read while there are no agents.

## 3. Connect VampGen

In Vercel, open the VampGen project:

1. Open **Environment Variables** in the sidebar. Add the name `VITE_SUPPORT_API_URL`, with
   the service's address as the value (for example `https://vampgen-support.onrender.com`).
   Choose only **Production**, because the service refuses other addresses, and click
   **Save**.
2. Open **Deployments**, click the **…** beside the latest production deployment, and
   choose **Redeploy**. The variable only applies to new deployments.

Then try it as a customer: ask the chat a question, ask for a person, and leave your
email. The ticket should appear in the workspace, and a reply from there should reach
your inbox.

## Good to know

- **Waking up.** The free plan sleeps after 15 quiet minutes. The service itself then
  needs about 30 seconds to start, plus the time Render takes.
- **Free hours.** Render's 750 free hours a month are shared by all free services in
  the workspace, VampGen's API included. Don't keep the service awake with a pinger:
  two services that never sleep need about 1,460 hours.
- **AI limit.** When Groq's daily limit is used up, the chat can't answer, but tickets
  are still saved. Their summary starts with "Needs sorting", because an agent has to
  set the category and priority.
- **Emails stop with "Brevo answered 401".** Brevo can start blocking addresses it
  hasn't seen, and Render's change. It turns this on by itself after 30 days without a new
  address. Under **Settings → Security → Authorized IPs**, allow Render's outbound
  addresses, or click **Deactivate for API**
  ([Brevo's guide](https://help.brevo.com/hc/en-us/articles/5740111683858)).
- **More agents, or a lost password.** Run this on your computer, with `DATABASE_URL`
  set to the Neon connection string:
  `python -m scripts.create_agent you@example.com "Your Name"`
- **Moving to the $7 plan.** Change `plan: free` to `plan: 0.5c-512mb` in `render.yaml`.

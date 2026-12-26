# Go live on Render

This puts the chatbot, tickets and agent workspace on one free Render service, and
connects VampGen's chat window to it. Keys go straight into Render, never into git
or a chat.

## 1. Get four things

| What | Where |
|---|---|
| Groq API key | [console.groq.com/keys](https://console.groq.com/keys) |
| Database | [console.neon.tech](https://console.neon.tech): create a **new project** in AWS US East 2 (Ohio), then **Connect** and copy the connection string |
| Brevo API key | [app.brevo.com](https://app.brevo.com): **Settings → SMTP & API → API keys** |
| Verified sender | In Brevo, under **Senders**: add the address customers should reply to, and confirm it by email |

Use a new Neon project, not VampGen's database, so that support never has access to
orders or accounts.

## 2. Create the service

1. Open [this Render link](https://render.com/deploy?repo=https://github.com/Avan1sh/customer-support-triage-router). It reads `render.yaml`.
2. Fill in the values it asks for:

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

In Vercel, open the VampGen project, add the environment variable
`VITE_SUPPORT_API_URL` with the service's address (for example
`https://vampgen-support.onrender.com`), and redeploy.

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
  hasn't seen, and Render's change. Allow Render's outbound addresses, or turn the
  blocking off, under **Settings → Security → Authorized IPs**
  ([Brevo's guide](https://help.brevo.com/hc/en-us/articles/5740111683858)).
- **More agents, or a lost password.** Run this on your computer, with `DATABASE_URL`
  set to the Neon connection string:
  `python -m scripts.create_agent you@example.com "Your Name"`
- **Moving to the $7 plan.** Change `plan: free` to `plan: 0.5c-512mb` in `render.yaml`.

# Demo script: 2 minutes

The video shows the spec's four success points, plus the Telegram voice note, on the live site
(https://vakil-sahayak.onrender.com) recorded on a phone. Every name and number is fictional.

**Before recording**
- Open the site in the phone browser 5 minutes early, so the free Render service is awake.
- Workspace in **English** (the default). Telegram is linked from the home page ("Get your briefing on Telegram").
- In the app, give one seeded client **your own** number and set "Updates by WhatsApp" (step 3 needs it).
- Screen recorder on, notifications off, battery and network icons tidy.

## Shot list

| Time | Screen | Action | Voice-over (Hindi or English) |
|---|---|---|---|
| 0:00–0:10 | Home | Scroll the cause list once: court plaques, "Date passed, needs update". | "District advocates run 100+ cases from a phone. Vakil Sahayak is built for them: Hindi-first, voice-first." |
| 0:10–0:20 | New draft | Section 138 notice, English, New matter. Tap **Record facts**. | "A cheque bounced. I just speak the facts." |
| 0:20–0:45 | Recording | Speak the **Rathore dictation** below (about 25 s). Stop. The transcript appears. Tap **Extract facts**. | — |
| 0:45–1:00 | Confirm facts | The drawer's address is flagged in red (it wasn't dictated). Type "45 Sector 11, Hiran Magri, Udaipur" and fill any other red field. Tap **Generate draft**. | "Every fact is shown before drafting, and anything missing blocks it. Nothing goes in unchecked." |
| 1:00–1:15 | Draft result | The "Draft — for advocate review" label, the preview, the deadline timeline with "verify before relying". Tap **Download .docx**, then **Generate in other language (हिंदी)**. | "Deadlines come from tested code, never from the AI. The draft is in Hindi or English." |
| 1:15–1:25 | Telegram | Show the 7 am briefing message from the morning (cases by court and deadlines). | "Every morning at 7, today's cases by court arrive on Telegram." |
| 1:25–1:40 | Case page → WhatsApp | Open the client's case. Simulate a hearing: next date in 2 weeks, tap **Record hearing**. Tap **Send on WhatsApp**: WhatsApp opens with the Hindi next-date message. | "After the hearing, the client gets the next date in Hindi. No more 'Vakil sahab, next date kab hai?'" |
| 1:40–1:50 | IPC → BNS | Type "IPC 420" → **BNS 318(4)**, with the official source. | "IPC to BNS, from the official table only, never guessed." |
| 1:50–2:00 | Telegram | Send `/draft s138`, then the cheque-bounce voice note; cut to the .docx arriving. | "Or just send a voice note to the bot, and the draft comes back." |

The Telegram voice note takes about a minute to return. Record it separately and cut it in.

## The Rathore dictation (web, 0:20)

The spec's transcript ("Client ka naam Suresh Jain, cheque ₹2,50,000, drawer Mahesh Kumar, cheque dated 1 November, bank
ne 15 November ko return kiya, reason funds insufficient. Notice banao.") leaves five required fields empty, too many to
type on camera. This version keeps its names, amount and dates and adds everything except the drawer's address, so the
confirm screen shows exactly one red field:

> "Client ka naam Suresh Jain, 14 Shastri Nagar, Udaipur. Unhone Mahesh Kumar ko business ke liye dhai lakh rupaye
> udhaar diye the. Mahesh ne cheque diya, number 004512, ₹2,50,000 ka, dated 1 November, Bank of Baroda, Surajpole
> branch. Bank ne 15 November ko return kiya, reason funds insufficient. Notice banao."

Expected extraction: amount ₹2,50,000, cheque date 01.11.2026, memo date 15.11.2026, drawer address empty.

## The Telegram voice note (1:50)

> "Mera client hai Suresh Kumar Mehta, rehne wala 14, Shastri Nagar, Udaipur. Unhone Ramesh Chandra Joshi ko teen lakh
> rupaye udhaar diye the, business ke liye, March 2026 mein. Ramesh Joshi rehte hain 22, Hiran Magri Sector 4, Udaipur.
> Ramesh ne paisa lautane ke liye cheque diya, cheque number 004512, date 15 October 2026, teen lakh rupaye ka, State Bank
> of India, Hiran Magri branch ka. Suresh ji ne cheque 25 November 2026 ko bank mein lagaya, aur 28 November 2026 ko
> cheque wapas aa gaya, return memo mein reason likha hai 'funds insufficient'. Ab Section 138 ka notice bhejna hai."

## If something fails while recording

- Microphone blocked: type the facts into the text box instead (the typed fallback is part of the design).
- "Demo limit reached for today": each workspace has 10 transcriptions and 20 drafts a day. Tap **Reset demo data** on the
  home page for a fresh workspace (then re-link Telegram and re-add your number).
- The OpenAI or Sarvam service is down: record the remaining shots and retake the draft later.

# RecoverIQ i18n Glossary

> **Draft notice:** All Hindi (`hi`) and Marathi (`mr`) terms in this glossary are **AI-drafted for demo purposes only** and **must be reviewed by a native speaker and legal/compliance team before use with real borrowers or staff**.

This glossary locks the exact Hindi and Marathi wording for core financial, legal, collections, and UI terms across RecoverIQ. Use these exact terms everywhere in `frontend/src/i18n/hi.json` and `frontend/src/i18n/mr.json`. Where a word can sound harsh, threatening, or legally imprecise, the neutral polite wording is chosen and flagged in the **Reviewer note** column.

| # | English | Hindi (draft) | Marathi (draft) | Reviewer note |
| --- | --- | --- | --- | --- |
| 1 | Overdue | बकाया | थकीत | Neutral financial term. Avoid harsh words like *डिफॉल्टर* / *चूककर्ता* when addressing borrowers directly. |
| 2 | Days past due (DPD) | देय तिथि से बीते दिन (DPD) | देय तारखेनंतरचे दिवस (DPD) | Keep `(DPD)` abbreviation for staff familiarity; consider shorter column header `DPD (दिन)` / `DPD (दिवस)` in narrow tables. |
| 3 | Missed EMI | छूटी हुई EMI | चुकलेली EMI | Keep `EMI` in Latin script as standard in Indian banking. |
| 4 | Amount due | देय राशि | देय रक्कम | Polite standard banking term. |
| 5 | Remaining balance | शेष राशि | उर्वरित रक्कम | Used after partial payment confirmation. |
| 6 | Overdue amount | बकाया राशि | थकीत रक्कम | Total overdue balance on the account. |
| 7 | Promise to pay (PTP) | भुगतान का वादा | पेमेंटचे आश्वासन | Neutral, respectful phrasing. Check whether *भुगतान का आश्वासन* is preferred over *वादा* in Hindi banking. |
| 8 | Open promise | सक्रिय वादा | सुरू आश्वासन | Refers to a promise whose due window has not yet resolved. |
| 9 | Promise kept | वादा पूरा हुआ | आश्वासन पाळले | Never implies `Paid` or `Closed` until payment gateway confirms. |
| 10 | Broken promise | टूटा हुआ वादा | मोडलेले आश्वासन | Internal/agent-facing label. Verify neutral tone with compliance. |
| 11 | Dispute | विवाद | वाद / तक्रार | Used `विवाद` (hi) and `तक्रार` (mr) as neutral complaint/dispute terms. Verify Marathi choice: *तक्रार* vs *वाद*. |
| 12 | Dispute resolution | विवाद समाधान | तक्रार निवारण | Manager action; never marks case `Paid` or `Closed`. |
| 13 | Escalation | एस्केलेशन | एस्केलेशन | Kept loanword where exact Hindi/Marathi equivalents are clunky in compact chips. Reviewer may approve *उच्च स्तर पर अग्रेषित* / *वरिष्ठांकडे पाठवले* for long labels. |
| 14 | Escalated to manager | मैनेजर को भेजा गया | व्यवस्थापकाकडे पाठवले | Neutral workflow state after a broken promise. |
| 15 | Payment confirmed | भुगतान की पुष्टि हुई | पेमेंटची पुष्टी झाली | Only displayed after verified gateway webhook confirmation. |
| 16 | Waiting for confirmation | पुष्टि की प्रतीक्षा | पुष्टीची प्रतीक्षा | Shown while payment is initiated but not yet settled. |
| 17 | Partial payment | आंशिक भुगतान | अर्धवट पेमेंट | Link remains active for remaining balance. |
| 18 | Settlement / Paid | भुगतान हो गया (Paid) | भरलेले (Paid) | For internal status chips, keep short (`भुगतान हो गया` / `भरलेले`). |
| 19 | Closed | बंद | बंद | Case closed only after confirmed payment. |
| 20 | Opt out / Stop reminders | रिमाइंडर संदेश बंद करें | स्मरणपत्र संदेश बंद करा | Borrower-facing; must stay clear and easy to find. Does not cancel the loan balance. |
| 21 | Do not contact | संपर्क न करें | संपर्क करू नका | Compliance flag stopping digital nudges. |
| 22 | Quiet hours | शांत घंटे (संपर्क वर्जित समय) | शांतता वेळ (संपर्क बंद) | Short label: `शांत घंटे` / `शांतता वेळ`. Regulatory 8 PM – 8 AM window. |
| 23 | Frequency cap | संपर्क सीमा | संपर्क मर्यादा | Max allowed contacts per week. |
| 24 | Risk score | जोखिम स्कोर | जोखीम गुण | Rule-based 0–100 score; always paired with reasons. |
| 25 | High risk / Medium / Low | उच्च जोखिम / मध्यम / कम | उच्च जोखीम / मध्यम / कमी | Always paired with border/text, never colour alone. |
| 26 | Score override | स्कोर ओवरराइड | गुण बदल (ओव्हरराइड) | Manager adjustment; preserves original system score. Verify Marathi *ओव्हरराइड* vs *बदल*. |
| 27 | Effective score | प्रभावी स्कोर | प्रभावी गुण | Active score after override (if any). |
| 28 | Audit trail / Audit log | ऑडिट लॉग | ऑडिट नोंद | Hash-chained, immutable record. *ऑडिट* is widely understood by bank staff. |
| 29 | Tamper / Integrity check | अखंडता जांच | अखंडता तपासणी | For hash-chain verification (`GET /audit/verify`). |
| 30 | Field agent | फ़ील्ड एजेंट | फील्ड एजंट | Staff role label. |
| 31 | Digital nudge | डिजिटल रिमाइंडर | डिजिटल स्मरणपत्र | Avoid *दबाव* / *चेतावनी* (pressure/warning). Always keep respectful. |
| 32 | Legal review | कानूनी समीक्षा | कायदेशीर आढावा | Internal manager escalation action only. **Do not** show as a threat to borrowers. |
| 33 | Hardship | आर्थिक कठिनाई | आर्थिक अडचण | Dispute/note reason; neutral and empathetic. |
| 34 | Collection rate | वसूली दर | वसुली दर | Manager dashboard metric. Confirm whether *वसूली* / *वसुली* or *संकलन* is preferred by bank compliance. |
| 35 | Cost per recovery | प्रति वसूली लागत | प्रति वसुली खर्च | Formula-backed metric; illustrative unit costs only. |
| 36 | Masked view | मास्क्ड दृश्य | लपवलेले (मास्क्ड) दृश्य | PII protection (`98XXXXX210`, `XXXX-1234`). |
| 37 | Reveal phone | फ़ोन नंबर दिखाएं | फोन नंबर दाखवा | Audited 30-second agent reveal. |
| 38 | Offline / Waiting to sync | ऑफ़लाइन / सिंक की प्रतीक्षा | ऑफलाइन / सिंकच्या प्रतीक्षेत | Shown when queued in IndexedDB outbox. |
| 39 | Sync now | अभी सिंक करें | आत्ता सिंक करा | Manual outbox flush trigger. |
| 40 | Check in (GPS) | GPS चेक-इन | GPS चेक-इन | Field visit verification with device timestamp & coordinates. |
| 41 | Borrower note | उधारकर्ता नोट | कर्जदार नोंद | Factual verbatim note; neutral term for borrower (`उधारकर्ता` / `कर्जदार`). |
| 42 | Sentiment | भावनात्मक रुख | भावनात्मक कल | Rule-based indicator; never a credit/risk score input. Verify natural Hindi/Marathi term with native speaker. |
| 43 | Privacy floor | गोपनीयता सीमा | गोपनीयता मर्यादा | Minimum notes required before showing aggregate sentiment. |
| 44 | Reassign case | केस पुनः सौंपें | केस पुन्हा नेमा | Manager allocation action. |
| 45 | Unrouted / Unassigned | अवंटित नहीं / असाइन नहीं | नेमलेले नाही | Queue states prior to allocation. |
| 46 | Default classification | डिफ़ॉल्ट वर्गीकरण | डिफॉल्ट वर्गीकरण | Configurable missed-EMI rule. |
| 47 | Learning loop | लर्निंग लूप | लर्निंग लूप | Weight-tuning suggestions from confirmed outcomes. |
| 48 | Suggestion pending | समीक्षा लंबित | आढावा प्रलंबित | Needs L1/Executive approval before applying. |
| 49 | Demo / Mock / Illustrative | डेमो / मॉक / उदाहरणात्मक | डेमो / मॉक / प्रातिनिधिक | Always keep visible on mock payments, nudges, and demo metrics. |
| 50 | Log out | लॉग आउट | लॉग आउट | Short, familiar control label for 44px buttons. |

## Do-not-translate tokens

Never translate or modify:
- Case references (`CASE-0001`, `DEMO-M10-*`, `DEMO-M9B-*`)
- Masked values (`98XXXXX210`, `XXXX-1234`, `a*****@example.com`)
- Numbers, Indian rupee grouping (`₹48,000`), ISO timestamps sent to API
- API status codes (`NEW`, `ASSIGNED`, `IN_PROGRESS`, `PROMISE_MADE`, `DISPUTED`, `PAID`, `CLOSED`)
- Audit action codes (`CONTACT_REVEALED`, `SYNC_BATCH_APPLIED`, `PROMISE_BROKEN`, etc.)
- API field names and JSON keys
- Server-provided free text (borrower notes, override reasons, score reasons, CSV filenames)

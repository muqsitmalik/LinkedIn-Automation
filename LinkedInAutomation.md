# LinkedIn Connection Discovery Assistant

**Document type:** Product requirements and implementation outline  
**Status:** Offline discovery and invitation preparation MVP  
**Last reviewed:** 5 December 2026

## Project objective

Help the user find relevant people to consider connecting with by organizing search criteria and presenting a reviewable prospect list, while keeping all LinkedIn access and connection decisions under the user's control.

The product must not log into LinkedIn, automate LinkedIn's website or app, collect profile data from LinkedIn, or send connection requests. It may store profile links and context supplied by the user, and prepare editable invitation notes locally. LinkedIn's User Agreement prohibits scraping and unauthorized automated methods to access the service or add contacts; its Help Center warns that prohibited tools and invitation activity can lead to restrictions. This design avoids those activities; no tool can guarantee that LinkedIn will never restrict an account for other reasons. See [LinkedIn's User Agreement](https://www.linkedin.com/legal/user-agreement) and [invitation restrictions](https://www.linkedin.com/help/linkedin/answer/a551012/invitation-restrictions).

## Problems it will solve

- Repeatedly translating networking goals into useful search terms and filters takes time.
- Prospects from permitted, user-authorized sources can be difficult to sort consistently against those criteria.
- The user needs a deliberate review step before deciding whether to connect with anyone.
- A tool that logs in, scrapes results, or automates LinkedIn actions could put the account at risk.

## Functional requirements

1. **Define a search brief.** Provide curated job-title, target-audience, search-category, and priority dropdowns, with additional keywords and company, industry, and location criteria.
2. **Prepare a search link.** Turn the brief into a URL for LinkedIn's People search and show the suggested filters for the user to apply manually. The user clicks the link, reviews results in their normal browser session, and can sign in there. The app does not read the resulting page or collect search results.
3. **Build a review list from authorized inputs.** Filter and sort candidates supplied directly by the user or from a source the user is authorized to use, including the user's own LinkedIn Connections CSV export. Do not fetch, scrape, or import LinkedIn search-result pages, profile pages, or browser data. Candidate details may be stored only when the user has the necessary rights or permission.
4. **Prepare invitation notes locally.** Use the user's own reason for connecting and optional introduction to prepare an editable note. Store drafts only in the local database. Do not generate notes from scraped profile data or send them to LinkedIn.
5. **Explain matches.** Show which entered criteria match each candidate and allow the user to review, dismiss, or annotate candidates before taking any action.
6. **Limit each review batch.** Show at most five new matching prospects in one run. Let the user record a review status such as Reviewed, Invitation sent manually, Connected, or Skip so later runs can show the next new prospects.
7. **Keep connection decisions manual.** The app may open a user-supplied LinkedIn profile link for manual review, but must not log in, click LinkedIn controls, send, schedule, or queue invitations, or send messages. Status updates only record what the user says they did manually.
8. **Keep data under user control.** Provide local deletion and, where data-use rights allow, export of the user's own authorized prospect list and notes.
9. **Support an authorized integration only as a gated future option.** Any LinkedIn API integration requires LinkedIn approval, documented permitted purpose, and compliance with its data-use and retention restrictions before implementation. The reviewed [People API documentation](https://learn.microsoft.com/en-us/linkedin/shared/integrations/people/overview) documents profile/connection functions and search by handle; it does not establish broad keyword-and-filter member discovery for general apps. LinkedIn states that most API permissions require explicit approval in its [API access guidance](https://learn.microsoft.com/en-us/linkedin/shared/authentication/getting-access).

## Non-functional requirements

- **Account safety:** No LinkedIn credentials, cookies, tokens, browser extensions, page scraping, UI automation, automated requests, or evasion of limits.
- **Human control:** The user clicks the generated search link, performs any additional filtering in LinkedIn, reviews profiles, and decides whether to connect.
- **Local drafts:** Invitation note text is prepared from user-entered context and remains editable in the local app.
- **Privacy:** Collect the minimum candidate information needed; keep it local by default; do not transmit prospect data to analytics or third parties; support deletion.
- **Operational logging:** Write local action events to `app.log`, rotating at 1 MB with three backups. Log action types and counts, not profile names, URLs, notes, invitation drafts, or search terms.
- **Security:** Do not request or store LinkedIn passwords or session tokens. Protect any local data and document backup/export behavior.
- **Transparency:** Clearly label which data came from the user's authorized input and why each candidate matched.
- **Reliability:** Filtering and sorting should be deterministic and should handle missing optional fields without losing records.
- **Policy maintenance:** Re-check LinkedIn terms and API permissions before adding any LinkedIn connection or data-fetching feature.

## Technology stack

- **Language:** Python 3.12 or later.
- **Interface:** Streamlit local application for entering search briefs and reviewing permitted candidate data.
- **Storage:** SQLite on the user's device for authorized candidate records and user-authored notes; include a clear-all option. Keep the rotating activity log beside the app.
- **Data exchange:** CSV only for user-authorized datasets, including the user's own LinkedIn Connections export, and user-controlled exports. Never accept scraped LinkedIn result/profile dumps as an input source.
- **LinkedIn connectivity:** No API, browser driver, browser extension, or LinkedIn credentials. The app only creates a user-clicked People search URL; the user's browser handles the page and session. Revisit API access only after LinkedIn grants the required permissions and legal/policy review confirms the intended use.
- **Run locally:** Install `requirements.txt`, then run `streamlit run app.py`. The prospect database is created as `prospects.sqlite3` beside the app and can be cleared from the interface.

## Scope and limitations

### In scope

- Create a keyword/filter search plan.
- Offer the provided engineering job titles, target groups, keyword categories, and priority audiences as selectable search-planning options.
- Generate a LinkedIn People search URL and show filter instructions for the user to apply manually in LinkedIn.
- Search, filter, and sort candidate records from authorized user-provided sources.
- Import the user's own LinkedIn Connections CSV export by mapping names, profile URL, company, and position.
- Store user-supplied profile links and locally prepared editable invitation notes.
- Present a review list with match explanations and personal follow-up notes.
- Show no more than five new matching prospects per run and track manually updated review statuses.
- Keep final profile review and all connection actions manual.

### Out of scope

- Automatically searching LinkedIn and returning its member results. This would require access to member data that the reviewed public API documentation does not make generally available; website scraping or browser automation conflicts with LinkedIn's published restrictions.
- Logging in to LinkedIn, reading pages, copying profile/search data, circumventing rate limits, or using third-party scraping datasets.
- Sending or scheduling connection invitations, messages, follows, endorsements, or any other LinkedIn action.
- Guaranteeing that the account cannot be restricted. The design removes the prohibited automation mechanisms described above, but only LinkedIn controls account enforcement.

### MVP acceptance criteria

- A user can enter keywords and filters and receive a clear, reusable search plan.
- The search planner offers curated job-title, audience, category, and priority choices.
- A user can filter a permitted candidate dataset and see an explainable list of matches.
- A user can prepare and edit local notes from user-provided context without sending them to LinkedIn.
- Each run shows at most five new matches; changing their status manually advances the next review batch.
- The application has no LinkedIn login, browser control, page scraping, or invitation-sending capability. The user opens the generated search link in their browser.
- The user can delete locally stored briefs, candidate data, and notes.

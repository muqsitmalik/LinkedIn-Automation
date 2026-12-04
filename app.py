"""Local prospect organizer and note preparer. This app does not connect to LinkedIn."""

from __future__ import annotations

import csv
import io
import logging
import re
import sqlite3
from pathlib import Path
from logging.handlers import RotatingFileHandler
from urllib.parse import urlencode, urlparse

import pandas as pd
import streamlit as st


DB_PATH = Path(__file__).with_name("prospects.sqlite3")
LOG_PATH = Path(__file__).with_name("app.log")
FIELDS = [
    "name", "title", "company", "industry", "location", "skills",
    "profile_url", "connection_reason", "invitation_draft", "source", "notes",
]
FILTER_FIELDS = ["title", "company", "industry", "location"]
REVIEW_STATUSES = ["New", "Reviewed", "Invitation sent manually", "Connected", "Skip"]

JOB_TITLES = [
    "Backend Software Engineer",
    "Cloud Software Engineer",
    "Software Development Engineer (SDE)",
    "Java / Python Backend Developer",
    "Platform Engineer",
    "DevOps Engineer",
    "Site Reliability Engineer (SRE)",
    "Senior Software Engineer",
    "Technical Recruiter – Software Engineering",
]

PEOPLE_TO_TARGET = {
    "Same-level engineers": {
        "roles": ["Software Engineers"],
        "objective": "Learn about openings and team referrals",
    },
    "Senior engineers": {
        "roles": ["Senior Software Engineers"],
        "objective": "Referrals and technical guidance",
    },
    "Tech leadership": {
        "roles": ["Tech Leads", "Staff Engineers"],
        "objective": "Understand hiring influence and team requirements",
    },
    "Management": {
        "roles": ["Engineering Managers", "Development Managers"],
        "objective": "Explore hiring opportunities",
    },
    "Recruitment": {
        "roles": ["Technical Recruiters", "Talent Acquisition"],
        "objective": "Find direct job opportunities",
    },
    "HR": {
        "roles": ["HR Business Partners", "HR Managers"],
        "objective": "Learn about hiring processes and openings",
    },
    "Architecture": {
        "roles": ["Software Architects", "Cloud Architects"],
        "objective": "Build industry connections and explore opportunities",
    },
    "Product leadership": {
        "roles": ["Technical Program Managers", "Product Managers"],
        "objective": "Build cross-team connections and explore opportunities",
    },
    "Alumni": {
        "roles": ["College Alumni", "Former Colleagues"],
        "objective": "Start with a warmer connection and explore referrals",
    },
}

SEARCH_CATEGORY_KEYWORDS = {
    "Hiring": ["Hiring Manager", "Technical Hiring"],
    "Recruitment": ["Talent Acquisition", "Technical Recruiter"],
    "Engineering": ["Engineering Lead", "Tech Lead"],
    "Management": ["Engineering Manager", "Software Development Manager"],
    "Seniority": ["Staff Engineer", "Principal Engineer"],
    "Cloud": ["Cloud Architect", "AWS Engineer", "Kubernetes Engineer"],
    "Networking": ["Engineering Alumni", "Former Employee"],
    "Startup": ["CTO", "Co-Founder", "VP Engineering"],
}

PRIORITY_TARGETS = {
    "1. Engineers at target companies": "Referrals",
    "2. Senior engineers": "Referrals and guidance",
    "3. Engineering managers": "Hiring opportunities",
    "4. Technical recruiters": "Job openings",
    "5. Tech leads": "Team-level opportunities",
    "6. Alumni": "Warm introductions",
    "7. CTOs / Founders": "Startup opportunities",
}

PRIORITY_SEARCH_TERMS = {
    "1. Engineers at target companies": ["Software Engineer"],
    "2. Senior engineers": ["Senior Software Engineer"],
    "3. Engineering managers": ["Engineering Manager"],
    "4. Technical recruiters": ["Technical Recruiter"],
    "5. Tech leads": ["Tech Lead"],
    "6. Alumni": ["Engineering Alumni", "Former Colleague"],
    "7. CTOs / Founders": ["CTO", "Founder"],
}


def configure_logger() -> logging.Logger:
    app_logger = logging.getLogger("connection_discovery")
    app_logger.setLevel(logging.INFO)
    app_logger.propagate = False
    log_path = LOG_PATH.resolve()
    has_file_handler = any(
        isinstance(handler, RotatingFileHandler)
        and Path(handler.baseFilename).resolve() == log_path
        for handler in app_logger.handlers
    )
    if not has_file_handler:
        handler = RotatingFileHandler(
            LOG_PATH,
            maxBytes=1_000_000,
            backupCount=3,
            encoding="utf-8",
        )
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        app_logger.addHandler(handler)
    return app_logger


logger = configure_logger()


def connect_db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS prospects (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            title TEXT DEFAULT '',
            company TEXT DEFAULT '',
            industry TEXT DEFAULT '',
            location TEXT DEFAULT '',
            skills TEXT DEFAULT '',
            profile_url TEXT DEFAULT '',
            connection_reason TEXT DEFAULT '',
            invitation_draft TEXT DEFAULT '',
            source TEXT NOT NULL,
            notes TEXT DEFAULT '',
            status TEXT NOT NULL DEFAULT 'New'
        )
        """
    )
    columns = {row["name"] for row in conn.execute("PRAGMA table_info(prospects)")}
    migrations = {
        "status": "TEXT NOT NULL DEFAULT 'New'",
        "profile_url": "TEXT DEFAULT ''",
        "connection_reason": "TEXT DEFAULT ''",
        "invitation_draft": "TEXT DEFAULT ''",
    }
    for column, definition in migrations.items():
        if column not in columns:
            conn.execute(f"ALTER TABLE prospects ADD COLUMN {column} {definition}")
    conn.commit()
    return conn


def clean(value: object) -> str:
    if value is None:
        return ""
    try:
        if pd.isna(value):
            return ""
    except (TypeError, ValueError):
        pass
    return str(value).strip()


def add_prospect(values: dict[str, object]) -> None:
    row = {field: clean(values.get(field, "")) for field in FIELDS}
    if not row["name"] or not row["source"]:
        raise ValueError("Name and source are required.")
    with connect_db() as conn:
        conn.execute(
            """INSERT INTO prospects
            (name, title, company, industry, location, skills, profile_url,
             connection_reason, invitation_draft, source, notes)
            VALUES (:name, :title, :company, :industry, :location, :skills, :profile_url,
             :connection_reason, :invitation_draft, :source, :notes)""",
            row,
        )
    logger.info("prospect_added")


def normalize_header(value: object) -> str:
    return re.sub(r"[^a-z0-9]+", "_", clean(value).casefold()).strip("_")


def linkedin_people_search_url(query: str) -> str:
    return "https://www.linkedin.com/search/results/people/?" + urlencode({"keywords": query})


def get_prospects() -> pd.DataFrame:
    with connect_db() as conn:
        rows = conn.execute(
            "SELECT id, name, title, company, industry, location, skills, profile_url, "
            "connection_reason, invitation_draft, source, notes, status "
            "FROM prospects ORDER BY name COLLATE NOCASE"
        ).fetchall()
    return pd.DataFrame([dict(row) for row in rows], columns=["id", *FIELDS, "status"])


def update_status(prospect_ids: list[int], status: str) -> None:
    if status not in REVIEW_STATUSES or not prospect_ids:
        return
    placeholders = ",".join("?" for _ in prospect_ids)
    with connect_db() as conn:
        conn.execute(
            f"UPDATE prospects SET status = ? WHERE id IN ({placeholders})",
            [status, *prospect_ids],
        )
    logger.info("prospect_status_updated status=%s count=%d", status, len(prospect_ids))


def import_csv(uploaded_file) -> tuple[int, list[str]]:
    content = uploaded_file.getvalue().decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(content))
    original_headers = reader.fieldnames or []
    normalized_headers = {normalize_header(header) for header in original_headers if header}
    linkedin_export = {"first_name", "last_name", "url"}.issubset(normalized_headers)
    if not ({"name", "full_name"} & normalized_headers) and not linkedin_export:
        raise ValueError(
            "CSV must include `name`, or be a LinkedIn Connections export with "
            "`First Name`, `Last Name`, and `URL` columns."
        )
    if "source" not in normalized_headers and not linkedin_export:
        raise ValueError("CSV must include a `source` column.")

    aliases = {
        "name": ("name", "full_name"),
        "title": ("title", "position", "job_title"),
        "company": ("company", "organization"),
        "industry": ("industry",),
        "location": ("location", "geographic_area"),
        "skills": ("skills",),
        "profile_url": ("profile_url", "url", "linkedin_url"),
        "connection_reason": ("connection_reason",),
        "invitation_draft": ("invitation_draft",),
        "source": ("source",),
        "notes": ("notes",),
        "first_name": ("first_name",),
        "last_name": ("last_name",),
    }

    count = 0
    skipped = 0
    rows = []
    for raw in reader:
        normalized = {normalize_header(key): value for key, value in raw.items() if key}
        row = {
            field: clean(next((normalized[key] for key in aliases[field] if key in normalized), ""))
            for field in FIELDS
        }
        if not row["name"] and linkedin_export:
            row["name"] = " ".join(
                part for part in [clean(normalized.get("first_name")), clean(normalized.get("last_name"))]
                if part
            )
        if not row["source"] and linkedin_export:
            row["source"] = "User-provided LinkedIn Connections export"
        if row["name"] and row["source"]:
            rows.append(tuple(row[field] for field in FIELDS))
        else:
            skipped += 1
    if rows:
        with connect_db() as conn:
            conn.executemany(
                """INSERT INTO prospects
                (name, title, company, industry, location, skills, profile_url,
                 connection_reason, invitation_draft, source, notes)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                rows,
            )
        count = len(rows)
    import_source = "linkedin_connections_export" if linkedin_export else "user_csv"
    logger.info("prospects_imported source=%s count=%d skipped=%d", import_source, count, skipped)
    messages = [f"Imported {count} prospect(s)."]
    if skipped:
        messages.append(f"Skipped {skipped} row(s) without both name and source.")
    return count, messages


def matching_rows(
    frame: pd.DataFrame,
    terms: list[str],
    match_mode: str,
    filters: dict[str, list[str]],
) -> pd.DataFrame:
    result = frame.copy()
    text_columns = ["name", "title", "company", "industry", "location", "skills", "notes"]

    if terms and not result.empty:
        searchable = result[text_columns].fillna("").astype(str).agg(" ".join, axis=1).str.casefold()
        checks = [searchable.str.contains(term.casefold(), regex=False) for term in terms]
        mask = checks[0]
        for check in checks[1:]:
            mask = (mask & check) if match_mode == "ALL" else (mask | check)
        result = result.loc[mask]

    for field, selected in filters.items():
        if selected:
            result = result[result[field].fillna("").isin(selected)]
    return result


def build_invitation_draft(name: str, reason: str, introduction: str = "") -> str:
    """Prepare a local editable note; this function never contacts LinkedIn."""
    name_parts = clean(name).split()
    first_name = name_parts[0] if name_parts else "there"
    reason = clean(reason)
    if not reason:
        return ""
    introduction = clean(introduction)
    intro_sentence = f" I'm {introduction}." if introduction else ""
    return f"Hi {first_name}, I noticed your work on {reason}.{intro_sentence} I'd be glad to connect."


def is_linkedin_profile_url(value: str) -> bool:
    parsed = urlparse(clean(value))
    return (
        parsed.scheme == "https"
        and parsed.hostname in {"linkedin.com", "www.linkedin.com"}
        and parsed.path not in {"", "/"}
    )


def save_invitation_draft(prospect_id: int, reason: str, draft: str) -> None:
    with connect_db() as conn:
        conn.execute(
            "UPDATE prospects SET connection_reason = ?, invitation_draft = ? WHERE id = ?",
            (clean(reason), clean(draft), prospect_id),
        )
    logger.info("invitation_draft_saved")


st.set_page_config(page_title="Connection Discovery Assistant", page_icon="🔎", layout="wide")
st.title("Connection Discovery Assistant")
st.caption("Local prospect organizer. It creates LinkedIn search links but does not read or automate LinkedIn pages.")

st.info(
    "Enter a search here and open its link in your browser to review LinkedIn results using your "
    "existing LinkedIn session. Then add prospects manually or import your own connections export. "
    "This app only filters data you enter or import; it does not read LinkedIn pages or send invitations."
)
st.caption("Local activity log: `app.log`. It records action types and counts, never profile details or search text.")

with st.expander("1. Build a LinkedIn search plan", expanded=True):
    left, right = st.columns([3, 2])
    with left:
        selected_job_titles = st.multiselect("Job titles", JOB_TITLES)
        selected_target_groups = st.multiselect(
            "People to target",
            list(PEOPLE_TO_TARGET),
        )
        for group in selected_target_groups:
            target = PEOPLE_TO_TARGET[group]
            st.caption(f"{group}: {', '.join(target['roles'])} · Goal: {target['objective']}")
    with right:
        no_priority = "No priority (optional)"
        priority_person = st.selectbox("Priority person", [no_priority, *PRIORITY_TARGETS])
        if priority_person != no_priority:
            search_terms = ", ".join(PRIORITY_SEARCH_TERMS[priority_person])
            st.caption(f"Focus objective: {PRIORITY_TARGETS[priority_person]} · Search terms: {search_terms}")
        selected_categories = st.multiselect(
            "Search categories",
            list(SEARCH_CATEGORY_KEYWORDS),
        )
        for category in selected_categories:
            st.caption(f"{category}: {', '.join(SEARCH_CATEGORY_KEYWORDS[category])}")
        raw_terms = st.text_input("Additional keywords (comma-separated)", placeholder="Java, AWS, referrals")
        companies = st.text_input("Company filter", placeholder="Acme")
        locations = st.text_input("Location filter", placeholder="Bengaluru")
        industries = st.text_input("Industry filter", placeholder="Software")
        st.caption("Company, location, and industry stay as manual LinkedIn filters; they are not added to the URL.")

    terms = list(selected_job_titles)
    if priority_person != no_priority:
        terms.extend(PRIORITY_SEARCH_TERMS[priority_person])
    for group in selected_target_groups:
        terms.extend(PEOPLE_TO_TARGET[group]["roles"])
    for category in selected_categories:
        terms.extend(SEARCH_CATEGORY_KEYWORDS[category])
    terms.extend(term.strip() for term in raw_terms.split(",") if term.strip())
    deduplicated_terms = []
    seen_terms = set()
    for term in terms:
        normalized_term = term.casefold()
        if normalized_term not in seen_terms:
            seen_terms.add(normalized_term)
            deduplicated_terms.append(term)
    terms = deduplicated_terms
    mode = st.radio("Match selected phrases", ["ANY", "ALL"], index=0, horizontal=True)
    joiner = " OR " if mode == "ANY" else " AND "
    query_text = joiner.join(f'"{term}"' for term in terms)
    if query_text:
        search_url = linkedin_people_search_url(query_text)
        st.markdown("**LinkedIn People search URL:**")
        st.code(search_url, language=None)
        st.link_button("Open LinkedIn People search", search_url)
    else:
        st.info("Choose a job title, target group, search category, or additional keyword to create a search URL.")
    filter_summary = []
    role_terms = [*selected_job_titles]
    for group in selected_target_groups:
        role_terms.extend(PEOPLE_TO_TARGET[group]["roles"])
    if role_terms:
        filter_summary.append("Role: " + ", ".join(dict.fromkeys(role_terms)))
    filter_summary.extend(
        f"{label}: {value.strip()}"
        for label, value in [("Company", companies), ("Location", locations), ("Industry", industries)]
        if value.strip()
    )
    if filter_summary:
        st.markdown("**Apply these filters manually in LinkedIn:** " + " · ".join(filter_summary))
    st.caption(
        "The link opens LinkedIn in this browser, where you can sign in and apply filters. "
        "Review results there, then add profile details to this app manually or import your own connections export."
    )

st.divider()
st.subheader("2. Manage an authorized prospect list")
with st.expander("Import CSV", expanded=False):
    st.write(
        "Required columns: `name`, `source`. Optional columns: `title`, `company`, `industry`, "
        "`location`, `skills`, `profile_url`, `connection_reason`, `invitation_draft`, `notes`."
    )
    st.caption(
        "You may import your own LinkedIn Connections CSV export. The app maps its First Name, "
        "Last Name, URL, Company, and Position columns. Do not upload scraped pages or search-result dumps."
    )
    uploaded = st.file_uploader("Choose an authorized CSV or your own LinkedIn export", type=["csv"], key="prospect_csv")
    if uploaded is not None and st.button("Import prospects"):
        try:
            count, messages = import_csv(uploaded)
            for message in messages:
                st.success(message) if count else st.warning(message)
        except (UnicodeDecodeError, csv.Error, ValueError) as exc:
            logger.warning("csv_import_failed error_type=%s", type(exc).__name__)
            st.error(str(exc))

with st.expander("Add a prospect manually", expanded=False):
    with st.form("add_prospect_form", clear_on_submit=True):
        col1, col2 = st.columns(2)
        with col1:
            name = st.text_input("Name *")
            title = st.text_input("Job title")
            company = st.text_input("Company")
            industry = st.text_input("Industry")
        with col2:
            location = st.text_input("Location")
            skills = st.text_input("Skills or relevant terms")
            profile_url = st.text_input("LinkedIn profile URL (optional; entered manually)")
            connection_reason = st.text_input("Specific reason to connect (optional)")
            source = st.text_input("Authorized source *", placeholder="CRM, referral, consented list")
            notes = st.text_area("Your notes")
        submitted = st.form_submit_button("Save prospect")
        if submitted:
            try:
                add_prospect({
                    "name": name, "title": title, "company": company, "industry": industry,
                    "location": location, "skills": skills, "profile_url": profile_url,
                    "connection_reason": connection_reason, "source": source, "notes": notes,
                })
                st.success("Prospect saved locally.")
            except ValueError as exc:
                st.error(str(exc))

frame = get_prospects()
st.subheader(f"3. Review up to five prospects ({len(frame)} prospect(s) available)")
if frame.empty:
    st.write("Add a prospect or import an authorized CSV to create a review list.")
else:
    filter_columns = st.columns(len(FILTER_FIELDS))
    selected_filters: dict[str, list[str]] = {}
    for col, field in zip(filter_columns, FILTER_FIELDS):
        options = sorted({value for value in frame[field].fillna("").astype(str) if value.strip()}, key=str.casefold)
        selected_filters[field] = col.multiselect(f"Filter by {field}", options, key=f"filter_{field}")

    results = matching_rows(frame, terms, mode, selected_filters)
    pending = results[results["status"] == "New"].head(5)
    visible_columns = [
        "name", "title", "company", "industry", "location", "skills",
        "profile_url", "connection_reason", "source", "notes", "status",
    ]
    st.write(
        f"There are **{len(results)}** matching prospect(s), including **{len(pending)}** new ones. "
        "This run shows at most five new prospects. Review profiles yourself and send any invitations manually."
    )
    if pending.empty:
        st.write("No new prospects match these filters. Add candidates or adjust your search criteria.")
    else:
        st.dataframe(pending[visible_columns], use_container_width=True, hide_index=True)
        st.markdown("#### Prepare a note for manual review")
        st.caption(
            "Notes are generated locally from information you provide. Review the profile and "
            "edit the text before sending it yourself in LinkedIn."
        )
        for _, row in pending.iterrows():
            prospect_id = int(row["id"])
            with st.expander(f"{row['name']} · {row['title']} · {row['company']}"):
                profile_url = clean(row["profile_url"])
                if profile_url and is_linkedin_profile_url(profile_url):
                    st.link_button("Open profile to review manually", profile_url)
                elif profile_url:
                    st.warning("The saved profile link is not a valid HTTPS LinkedIn URL.")

                reason_key = f"reason_{prospect_id}"
                intro_key = f"intro_{prospect_id}"
                draft_key = f"draft_{prospect_id}"
                if reason_key not in st.session_state:
                    st.session_state[reason_key] = clean(row["connection_reason"])
                if intro_key not in st.session_state:
                    st.session_state[intro_key] = ""
                if draft_key not in st.session_state:
                    st.session_state[draft_key] = clean(row["invitation_draft"])

                st.text_input(
                    "Specific reason to connect",
                    key=reason_key,
                    placeholder="A shared project, topic, event, or referral",
                )
                st.text_input("Your short introduction (optional)", key=intro_key)
                if st.button("Generate or refresh note", key=f"generate_{prospect_id}"):
                    st.session_state[draft_key] = build_invitation_draft(
                        str(row["name"]),
                        st.session_state[reason_key],
                        st.session_state[intro_key],
                    )
                st.text_area(
                    "Editable invitation note",
                    key=draft_key,
                    height=110,
                    help="This is only a local draft. Copy and send it manually if it is appropriate.",
                )
                if st.button("Save local note", key=f"save_draft_{prospect_id}"):
                    save_invitation_draft(
                        prospect_id,
                        st.session_state[reason_key],
                        st.session_state[draft_key],
                    )
                    st.success("Saved locally. No LinkedIn action was taken.")

        with st.form("update_review_status"):
            labels = {
                int(row["id"]): " · ".join(
                    part for part in [
                        str(row["name"]), str(row["title"]), str(row["company"])
                    ] if part and part != "nan"
                )
                for _, row in pending.iterrows()
            }
            selected_ids = st.multiselect(
                "Select prospects whose review status you want to update",
                options=list(labels),
                format_func=lambda prospect_id: labels[prospect_id],
            )
            next_status = st.selectbox(
                "Set status",
                [status for status in REVIEW_STATUSES if status != "New"],
                help="Use this only after you have reviewed or acted on the person manually in LinkedIn.",
            )
            if st.form_submit_button("Save review status"):
                if selected_ids:
                    update_status(selected_ids, next_status)
                    st.rerun()
                else:
                    st.warning("Select at least one prospect.")

    export_columns = [*visible_columns, "invitation_draft"]
    csv_bytes = pending[export_columns].to_csv(index=False).encode("utf-8")
    st.download_button(
        "Export this five-person review batch as CSV",
        data=csv_bytes,
        file_name="prospect_review_list.csv",
        mime="text/csv",
        disabled=pending.empty,
    )

    st.divider()
    with st.expander("Delete local prospect data"):
        st.warning("This permanently deletes all prospects stored in the local database.")
        if st.button("Delete all prospects", type="secondary"):
            with connect_db() as conn:
                deleted_count = conn.execute("SELECT COUNT(*) FROM prospects").fetchone()[0]
                conn.execute("DELETE FROM prospects")
            logger.warning("prospects_deleted count=%d", deleted_count)
            st.rerun()

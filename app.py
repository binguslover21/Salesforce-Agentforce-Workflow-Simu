import json
import os
import re
from pathlib import Path
from textwrap import dedent

import streamlit as st


BASE_DIR = Path(__file__).parent
DATA_DIR = BASE_DIR / "data"
KNOWLEDGE_BASE_PATH = DATA_DIR / "knowledge_base.json"
SAMPLE_CASES_PATH = DATA_DIR / "sample_cases.json"
WORKFLOW_DOC_PATH = BASE_DIR / "docs" / "workflow_documentation.md"


CATEGORY_RULES = {
    "Connectivity issue": [
        "connectivity",
        "latency",
        "packet loss",
        "network",
        "intermittent",
        "cross connect down",
        "circuit",
    ],
    "Access request": [
        "access",
        "permission",
        "role",
        "provision",
        "user",
        "entitlement",
        "approval",
    ],
    "Billing discrepancy": [
        "billing",
        "invoice",
        "charge",
        "credit",
        "refund",
        "dispute",
        "overcharged",
    ],
    "Service outage": [
        "outage",
        "down",
        "unavailable",
        "service interruption",
        "site unavailable",
        "major incident",
    ],
    "Deployment delay": [
        "deployment",
        "delay",
        "implementation",
        "install",
        "provisioning",
        "go-live",
        "activation",
    ],
    "Portal login issue": [
        "login",
        "password",
        "mfa",
        "portal",
        "authentication",
        "locked out",
        "single sign-on",
        "sso",
    ],
    "Cross-connect request": [
        "cross-connect",
        "cross connect",
        "loa",
        "cfa",
        "fiber",
        "patch",
        "interconnection",
        "demarc",
    ],
}

URGENCY_KEYWORDS = {
    "critical": [
        "outage",
        "down",
        "security",
        "data loss",
        "breach",
        "sla breach",
        "production impact",
        "all users",
    ],
    "high": [
        "urgent",
        "escalated",
        "sla",
        "repeated issue",
        "repeat issue",
        "billing dispute",
        "blocked",
        "customer executive",
    ],
    "medium": [
        "intermittent",
        "degraded",
        "delay",
        "pending",
        "unable to access",
        "not working",
    ],
}

ESCALATION_TRIGGERS = [
    "outage",
    "security",
    "billing dispute",
    "data loss",
    "sla breach",
    "repeated issue",
    "repeat issue",
    "prior escalation",
    "previous escalation",
    "unresolved",
    "failed resolution",
    "still not resolved",
]

QUEUE_BY_CATEGORY = {
    "Connectivity issue": "Network Support",
    "Access request": "Account Access Operations",
    "Billing discrepancy": "Billing Operations",
    "Service outage": "Major Incident Management",
    "Deployment delay": "Implementation Project Team",
    "Portal login issue": "Digital Portal Support",
    "Cross-connect request": "Interconnection Services",
    "General support": "Customer Support Triage",
}

NEXT_ACTION_BY_CATEGORY = {
    "Connectivity issue": "Validate circuit status, confirm affected locations, and request recent timestamps or traceroute results.",
    "Access request": "Verify requester authorization, confirm the needed role, and submit access provisioning after approval.",
    "Billing discrepancy": "Compare the disputed invoice line items with the contract and open a billing review case.",
    "Service outage": "Check incident status, notify the major incident queue, and prepare a customer impact update.",
    "Deployment delay": "Review the implementation milestone, identify the blocker, and send an updated target date.",
    "Portal login issue": "Confirm user identity, check account lockout or MFA state, and guide password or SSO recovery.",
    "Cross-connect request": "Confirm LOA/CFA details, site, cage, and demarc information before routing to interconnection services.",
    "General support": "Clarify the customer impact, collect missing details, and route the case to support triage.",
}


def load_json(path):
    try:
        with path.open("r", encoding="utf-8") as file:
            return json.load(file)
    except FileNotFoundError:
        st.error(f"Required data file not found: `{path}`")
        st.info(
            "If this is running on Streamlit Cloud, make sure the `data/` folder "
            "was committed to GitHub with `knowledge_base.json` and `sample_cases.json`."
        )
        st.stop()


def normalize(text):
    return re.sub(r"\s+", " ", (text or "").lower()).strip()


def count_keyword_hits(text, keywords):
    return sum(1 for keyword in keywords if keyword in text)


def create_case_text(case):
    return " ".join(
        [
            case.get("subject", ""),
            case.get("description", ""),
            case.get("product_service", ""),
            case.get("current_priority", ""),
            case.get("existing_notes", ""),
            case.get("account_type", ""),
        ]
    )


def classify_issue(case_text):
    normalized_text = normalize(case_text)
    scores = {
        category: count_keyword_hits(normalized_text, keywords)
        for category, keywords in CATEGORY_RULES.items()
    }
    best_category = max(scores, key=scores.get)
    best_score = scores[best_category]

    if best_score == 0:
        return "General support", scores, 0
    return best_category, scores, best_score


def estimate_urgency(case_text):
    normalized_text = normalize(case_text)
    critical_hits = [
        keyword for keyword in URGENCY_KEYWORDS["critical"] if keyword in normalized_text
    ]
    high_hits = [keyword for keyword in URGENCY_KEYWORDS["high"] if keyword in normalized_text]
    medium_hits = [
        keyword for keyword in URGENCY_KEYWORDS["medium"] if keyword in normalized_text
    ]

    if critical_hits:
        return "Critical", "High urgency", critical_hits
    if high_hits:
        return "High", "Elevated urgency", high_hits
    if medium_hits:
        return "Medium", "Moderate urgency", medium_hits
    return "Low", "Normal urgency", []


def calculate_confidence(category_hit_count, urgency_hits, recommended_articles):
    score = 45
    score += min(category_hit_count * 12, 30)
    score += min(len(urgency_hits) * 5, 10)
    score += 10 if recommended_articles else 0
    return max(15, min(score, 95))


def recommend_articles(category, case_text, knowledge_base, limit=3):
    normalized_text = normalize(case_text)
    scored_articles = []

    for article in knowledge_base:
        score = 0
        if article["category"] == category:
            score += 5
        score += count_keyword_hits(normalized_text, [keyword.lower() for keyword in article["keywords"]])
        if article["category"] == "Escalation policy":
            score += count_keyword_hits(normalized_text, ESCALATION_TRIGGERS)
        if score > 0:
            scored_articles.append((score, article))

    scored_articles.sort(key=lambda item: item[0], reverse=True)
    return [article for _, article in scored_articles[:limit]]


def summarize_case_rule_based(case):
    subject = case.get("subject", "").strip() or "Untitled support case"
    description = case.get("description", "").strip()
    product = case.get("product_service", "").strip() or "the affected service"
    customer = case.get("customer_name", "").strip() or "The customer"
    account_type = case.get("account_type", "").strip() or "unspecified account"

    if description:
        first_sentence = re.split(r"(?<=[.!?])\s+", description)[0]
        detail = first_sentence[:220]
    else:
        detail = "No detailed description was provided."

    return (
        f"{customer} ({account_type}) opened a case about {subject}. "
        f"The issue affects {product}. {detail}"
    )


def escalation_recommendation(case_text, confidence, suggested_priority):
    normalized_text = normalize(case_text)
    triggers = [trigger for trigger in ESCALATION_TRIGGERS if trigger in normalized_text]
    should_escalate = bool(triggers) or confidence < 55 or suggested_priority in {"Critical", "High"}

    if should_escalate:
        if confidence < 55 and not triggers:
            reason = "Confidence is low, so a human should validate the recommendation."
        else:
            reason = "Escalation trigger(s): " + ", ".join(triggers or [suggested_priority.lower()])
        return True, reason
    return False, "No escalation trigger detected; normal support handling is appropriate."


def analyze_case(case, knowledge_base):
    case_text = create_case_text(case)
    category, category_scores, category_hit_count = classify_issue(case_text)
    suggested_priority, sentiment, urgency_hits = estimate_urgency(case_text)
    articles = recommend_articles(category, case_text, knowledge_base)
    confidence = calculate_confidence(category_hit_count, urgency_hits, articles)
    requires_escalation, escalation_reason = escalation_recommendation(
        case_text, confidence, suggested_priority
    )

    if requires_escalation and category != "Service outage":
        escalation_article = next(
            (
                article
                for article in knowledge_base
                if article["category"] == "Escalation policy"
            ),
            None,
        )
        if escalation_article and escalation_article not in articles:
            articles = (articles + [escalation_article])[:3]

    return {
        "summary": summarize_case_rule_based(case),
        "category": category,
        "category_scores": category_scores,
        "sentiment": sentiment,
        "urgency_keywords": urgency_hits,
        "suggested_priority": suggested_priority,
        "recommended_queue": QUEUE_BY_CATEGORY.get(category, QUEUE_BY_CATEGORY["General support"]),
        "next_best_action": NEXT_ACTION_BY_CATEGORY.get(
            category, NEXT_ACTION_BY_CATEGORY["General support"]
        ),
        "requires_escalation": requires_escalation,
        "escalation_reason": escalation_reason,
        "confidence": confidence,
        "articles": articles,
    }


def build_case_assist_brief(analysis):
    articles = "\n".join(
        f"- {article['title']} ({article['category']}): {article['summary']}"
        for article in analysis["articles"]
    )
    escalation_text = (
        f"Yes - {analysis['escalation_reason']}"
        if analysis["requires_escalation"]
        else f"No - {analysis['escalation_reason']}"
    )

    return dedent(
        f"""
        Generated Case Assist Brief

        Short case summary:
        {analysis['summary']}

        Recommended category:
        {analysis['category']}

        Recommended priority:
        {analysis['suggested_priority']}

        Suggested queue/team:
        {analysis['recommended_queue']}

        Suggested next-best action:
        {analysis['next_best_action']}

        Escalation recommendation:
        {escalation_text}

        Recommended knowledge articles:
        {articles or "- No matching article found."}

        Confidence score:
        {analysis['confidence']}%
        """
    ).strip()


def maybe_generate_ai_summary(case, analysis):
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        return None, "OPENAI_API_KEY was not found, so the app used the local rule-based summary."

    try:
        from openai import OpenAI

        client = OpenAI(api_key=api_key)
        response = client.responses.create(
            model="gpt-4.1-mini",
            input=[
                {
                    "role": "system",
                    "content": "You help support agents summarize CRM cases. Be concise and do not invent facts.",
                },
                {
                    "role": "user",
                    "content": json.dumps(
                        {
                            "case": case,
                            "rule_based_analysis": {
                                "category": analysis["category"],
                                "priority": analysis["suggested_priority"],
                                "queue": analysis["recommended_queue"],
                                "next_best_action": analysis["next_best_action"],
                            },
                        },
                        indent=2,
                    ),
                },
            ],
            temperature=0.2,
        )
        return response.output_text, None
    except Exception as error:
        return None, f"AI-assisted mode was unavailable: {error}"


def initialize_case_state(sample_cases):
    defaults = sample_cases[0] if sample_cases else {}
    field_defaults = {
        "customer_name": defaults.get("customer_name", ""),
        "account_type": defaults.get("account_type", "Enterprise"),
        "subject": defaults.get("subject", ""),
        "description": defaults.get("description", ""),
        "product_service": defaults.get("product_service", ""),
        "current_priority": defaults.get("current_priority", "Medium"),
        "existing_notes": defaults.get("existing_notes", ""),
    }
    for key, value in field_defaults.items():
        st.session_state.setdefault(key, value)


def load_sample_into_state(sample):
    for key in [
        "customer_name",
        "account_type",
        "subject",
        "description",
        "product_service",
        "current_priority",
        "existing_notes",
    ]:
        st.session_state[key] = sample.get(key, "")


def render_metric_examples():
    st.subheader("Metrics this workflow could improve")
    metric_rows = [
        ("Time to triage", "Reduce manual reading and routing time per case."),
        ("Average handle time", "Give agents a ready brief and next action."),
        ("First response time", "Help draft a faster initial response path."),
        ("Escalation rate", "Route high-impact cases earlier and more consistently."),
        ("Case backlog", "Prioritize risky cases before routine work."),
        ("Knowledge article usage", "Surface relevant articles during triage."),
        ("Customer satisfaction", "Improve speed, consistency, and follow-through."),
    ]
    columns = st.columns(2)
    for index, (metric, description) in enumerate(metric_rows):
        with columns[index % 2]:
            st.metric(metric, "Example KPI")
            st.caption(description)


def render_case_assist_tab(knowledge_base, sample_cases):
    initialize_case_state(sample_cases)

    with st.sidebar:
        st.header("Sample cases")
        sample_names = [case["name"] for case in sample_cases]
        selected_name = st.selectbox("Load a scenario", sample_names)
        selected_sample = next(case for case in sample_cases if case["name"] == selected_name)
        if st.button("Load selected case", use_container_width=True):
            load_sample_into_state(selected_sample)
            st.rerun()

        st.divider()
        use_ai_summary = st.checkbox(
            "Optional AI-assisted summary",
            value=False,
            help="Uses OpenAI only when OPENAI_API_KEY is configured. The prototype works fully without it.",
        )
        st.caption("Rule-based triage is always available locally.")

    st.subheader("Support case input")
    with st.form("case_input_form"):
        left, right = st.columns(2)
        with left:
            customer_name = st.text_input("Customer name", key="customer_name")
            account_type = st.selectbox(
                "Account type",
                ["Enterprise", "Strategic", "Mid-market", "Partner", "Trial", "Other"],
                key="account_type",
            )
            product_service = st.text_input("Product/service affected", key="product_service")
        with right:
            subject = st.text_input("Case subject", key="subject")
            current_priority = st.selectbox(
                "Current priority", ["Low", "Medium", "High", "Critical"], key="current_priority"
            )

        description = st.text_area("Case description", height=130, key="description")
        existing_notes = st.text_area("Existing case notes", height=110, key="existing_notes")
        submitted = st.form_submit_button("Generate case assist", use_container_width=True)

    case = {
        "customer_name": customer_name,
        "account_type": account_type,
        "subject": subject,
        "description": description,
        "product_service": product_service,
        "current_priority": current_priority,
        "existing_notes": existing_notes,
    }

    if not submitted and "last_analysis" not in st.session_state:
        st.info("Load a sample case or enter case details, then generate the assist brief.")
        return

    if submitted:
        st.session_state.last_case = case
        st.session_state.last_analysis = analyze_case(case, knowledge_base)

    analysis = st.session_state.last_analysis
    active_case = st.session_state.get("last_case", case)

    st.divider()
    st.subheader("Agentforce-style support assistance")

    summary = analysis["summary"]
    if use_ai_summary:
        ai_summary, ai_error = maybe_generate_ai_summary(active_case, analysis)
        if ai_summary:
            summary = ai_summary
            st.success("AI-assisted summary generated. Triage recommendations remain rule-based.")
        else:
            st.warning(ai_error)

    metric_columns = st.columns(4)
    metric_columns[0].metric("Category", analysis["category"])
    metric_columns[1].metric("Suggested priority", analysis["suggested_priority"])
    metric_columns[2].metric("Confidence", f"{analysis['confidence']}%")
    metric_columns[3].metric(
        "Escalation", "Required" if analysis["requires_escalation"] else "Not required"
    )

    st.write("**Case summary**")
    st.write(summary)

    details_left, details_right = st.columns(2)
    with details_left:
        st.write("**Sentiment/customer urgency**")
        st.write(analysis["sentiment"])
        st.write("**Recommended queue/team**")
        st.write(analysis["recommended_queue"])
        st.write("**Escalation rationale**")
        st.write(analysis["escalation_reason"])
    with details_right:
        st.write("**Next-best action**")
        st.write(analysis["next_best_action"])
        st.write("**Urgency keyword signals**")
        st.write(", ".join(analysis["urgency_keywords"]) or "No high-impact urgency keywords found.")

    st.write("**Relevant knowledge article suggestions**")
    for article in analysis["articles"]:
        with st.container(border=True):
            st.write(f"**{article['title']}**")
            st.caption(article["category"])
            st.write(article["summary"])

    st.subheader("Generated Case Assist Brief")
    brief = build_case_assist_brief({**analysis, "summary": summary})
    st.text_area("Copyable brief", value=brief, height=360)

    st.divider()
    render_metric_examples()


def render_markdown_doc(path):
    if path.exists():
        st.markdown(path.read_text(encoding="utf-8"))
    else:
        st.warning(f"Documentation file not found: {path}")


def render_guardrails_tab():
    st.subheader("Guardrails")
    st.markdown(
        """
        - AI should assist support agents, not blindly replace them.
        - Human review is required for low-confidence or high-impact cases.
        - CRM data quality matters because automation depends on accurate fields, notes, and history.
        - Knowledge articles must be current, approved, and mapped to real support workflows.
        - Sensitive customer and account data should be handled carefully and only used for support purposes.
        - Escalation rules should be documented, reviewed, and consistently applied.
        - AI recommendations should be logged for auditability, especially when they affect routing or priority.
        """
    )
    st.info(
        "This prototype is intentionally conservative: it recommends, explains, and escalates rather than making irreversible CRM changes."
    )

    render_metric_examples()


def main():
    st.set_page_config(
        page_title="Customer Support Automation Workflow Prototype",
        page_icon="",
        layout="wide",
    )

    knowledge_base = load_json(KNOWLEDGE_BASE_PATH)
    sample_cases = load_json(SAMPLE_CASES_PATH)

    st.title("Customer Support Automation Workflow Prototype")
    st.caption(
        "A local, rule-based Agentforce-adjacent simulation for Salesforce-style support case triage."
    )

    case_tab, workflow_tab, guardrails_tab = st.tabs(
        ["Case Assist", "Workflow Documentation", "Guardrails"]
    )

    with case_tab:
        render_case_assist_tab(knowledge_base, sample_cases)

    with workflow_tab:
        render_markdown_doc(WORKFLOW_DOC_PATH)

    with guardrails_tab:
        render_guardrails_tab()


if __name__ == "__main__":
    main()

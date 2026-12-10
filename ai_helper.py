"""Rule-based helpers: donation FAQ answers and request summaries.

These use fixed keyword rules and templates (no AI model, no API key, work offline). To use a real LLM later, replace `answer_faq` /
`summarize_request` with calls to your model provider and keep the same return values.
Eligibility information here is general guidance only and always needs professional review.
"""

DISCLAIMER = "General information only. Final eligibility is decided by qualified medical staff at screening."


def _faqs(gap_days):
    return [
        ("Who can donate blood?",
         "Healthy adults aged 18-65 weighing at least 50 kg can usually donate. Medical staff check your haemoglobin, "
         "pulse, blood pressure and health history before every donation.",
         ["who", "eligible", "eligibility", "age", "weight", "can i donate", "requirements"]),
        ("How often can I donate?",
         f"Whole-blood donors usually wait at least {gap_days} days between donations. BloodLink blocks bookings "
         "inside that window.",
         ["often", "gap", "again", "frequency", "how long between", "next donation"]),
        ("How long does a donation take?",
         "The blood draw takes about 10 minutes. With registration, screening and rest afterwards, plan for 45-60 minutes.",
         ["how long", "time", "duration", "minutes", "take"]),
        ("How should I prepare?",
         "Eat a normal meal, drink plenty of water, sleep well and carry a photo ID. Avoid fatty food just before donating.",
         ["prepare", "before", "preparation", "eat", "food", "ready"]),
        ("What should I do afterwards?",
         "Rest for 10-15 minutes, drink extra fluids, and skip heavy exercise for 24 hours. Tell staff if you feel dizzy.",
         ["after", "afterwards", "aftercare", "dizzy", "recover", "exercise"]),
        ("Who should not donate?",
         "People with fever or infection, anaemia, recent surgery, tattoos or piercings in the last few months, pregnancy "
         "or breastfeeding, and some medications may be deferred. Screening staff make the final decision.",
         ["cannot", "can't", "not donate", "defer", "deferral", "tattoo", "medicine", "medication", "pregnant", "ill"]),
        ("Which blood groups are compatible?",
         "O- can give to everyone, AB+ can receive from everyone. Otherwise match by ABO and Rh group; "
         "the hospital performs the final cross-match.",
         ["compatible", "compatibility", "group", "universal", "match", "o-", "ab+"]),
        ("How do I request blood?",
         "Create a requester account, submit a request with patient, group, units, hospital and urgency, then bring the "
         "doctor's requisition to the blood bank. Admins review requests by urgency.",
         ["request", "need blood", "require", "apply", "patient", "hospital"]),
        ("How are requests prioritised?",
         "Critical requests come first, then urgent, then normal. Within each level, the earliest needed-by date is reviewed first.",
         ["priority", "prioritised", "prioritized", "urgent", "critical", "review", "approve"]),
    ]


def faq_list(gap_days=90):
    return [(q, a) for q, a, _ in _faqs(gap_days)]


def answer_faq(question, gap_days=90):
    words = (question or "").lower()
    best, best_score = None, 0
    for q, a, keys in _faqs(gap_days):
        score = sum(1 for k in keys if k in words)
        if score > best_score:
            best, best_score = (q, a), score
    return best


def summarize_request(req, stock_units, donor_count, issuable):
    """Template-based summary shown to admins when they review a request (no AI model involved)."""
    parts = [
        f"{req['urgency'].capitalize()} request for {req['units']} unit(s) of {req['blood_group']} "
        f"for {req['patient_name']} at {req['hospital']}"
        + (f", {req['city']}" if req["city"] else "")
        + (f", needed by {req['needed_by']}." if req["needed_by"] else "."),
    ]
    if req["reason"]:
        parts.append(f"Reason given: {req['reason'].strip().rstrip('.')}.")

    if stock_units >= req["units"]:
        parts.append(f"Stock check: {stock_units} unit(s) of {req['blood_group']} on hand, enough to fulfil this request.")
    elif issuable:
        alt = ", ".join(f"{g} ({u})" for g, u in issuable)
        parts.append(
            f"Stock check: only {stock_units} unit(s) of {req['blood_group']} on hand. "
            f"Compatible stock available: {alt}."
        )
    else:
        parts.append(f"Stock check: only {stock_units} unit(s) of {req['blood_group']} and no compatible stock.")

    where = f" in {req['city']}" if req["city"] else ""
    parts.append(
        f"Available donor profiles with a compatible blood group{where}: {donor_count}. "
        "These are profiles marked available, not screened donors; staff must contact and screen them."
    )
    parts.append("Verify the doctor's requisition before approval. This summary is rule-based and not medical advice.")
    return " ".join(parts)

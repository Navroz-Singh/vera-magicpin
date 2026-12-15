"""Outbound customer messages contain only purpose-specific details."""

from datetime import datetime

from vera.strategies.common import day


def phrase(plan, en, mix, hi):
    return {"hi": hi, "hi-en": mix}.get(plan.language, en)


def time_label(e):
    when = datetime.fromisoformat(e.window)
    return f"{when.day} {when.strftime('%b')}, {when.hour % 12 or 12}:{when.minute:02} {'pm' if when.hour >= 12 else 'am'}"


def date_label(val):
    d = day(val)
    return f"{d.day} {d.strftime('%b')}"


def route(plan):
    return next(e.value.unpack() for e in plan.candidate.evidence if e.unit == "delivery route")


def options(plan):
    return tuple(e for e in plan.claims if e.unit == "instant")


def copy(plan):
    k = plan.intent
    data = {e.path: e.value.unpack() for e in plan.claims}

    def say(*args):
        return phrase(plan, *args)

    choices = options(plan)
    if k == "recall_due":
        due = date_label(data["payload.due_date"])
        service = data["payload.service_due"].replace("_", " ")
        hook = say(
            f"Your {service} is due on {due}.",
            f"Aapki {service} ki date {due} hai.",
            f"आपकी {service} की तारीख {due} है।",
        )
    elif k == "trial_followup":
        date = date_label(data["payload.trial_date"])
        if route(plan) == "whatsapp_via_parent":
            hook = say(
                f"For the parent or guardian, following up on the kids’ trial on {date}.",
                f"Parent ke liye, {date} ke kids’ trial ka follow-up.",
                f"अभिभावक के लिए, {date} के बच्चों के ट्रायल के बारे में।",
            )
        else:
            hook = say(
                f"Following up on your trial on {date}.",
                f"{date} ke trial ke baad ek sawaal.",
                f"{date} के ट्रायल के बाद एक सवाल।",
            )
    elif k == "appointment_tomorrow":
        slot = time_label(next(e for e in plan.claims if e.unit == "booking"))
        return say(
            f"A reminder for your appointment tomorrow, {slot}.",
            f"Kal aapki appointment hai, {slot}.",
            f"आपकी अपॉइंटमेंट कल है, {slot}।",
        ), say(
            "Can you attend? Reply YES or CANCEL.",
            "Aa paayenge? YES ya CANCEL likhein.",
            "क्या आप आ सकेंगे? YES या CANCEL लिखें।",
        )
    elif k == "chronic_refill_due":
        d = datetime.fromisoformat(next(e.window for e in plan.claims if e.unit == "reminder date"))
        date = f"{d.day} {d.strftime('%b')}"
        lead = (
            say(
                "For the family contact. ",
                "Family contact ke liye. ",
                "परिवार के संपर्क व्यक्ति के लिए। ",
            )
            if route(plan) == "whatsapp_via_son"
            else ""
        )
        return lead + say(
            f"Refill reminder for {date}.",
            f"{date} ka refill reminder.",
            f"{date} की रीफिल की याद दिला रहे हैं।",
        ), say(
            "Would you like the steps to check availability?",
            "Availability check karne ke steps chahiye?",
            "क्या आप उपलब्धता जाँचने का तरीका जानना चाहेंगे?",
        )
    elif k == "wedding_package_followup":
        date = date_label(data["payload.wedding_date"])
        return say(
            f"Your wedding date is listed as {date}. Let’s build on your bridal trial.",
            f"{date} se pehle, bridal trial ka follow-up.",
            f"{date} से पहले आपके ब्राइडल ट्रायल के बारे में।",
        ), say(
            "Want a short preparation checklist?",
            "Ek chhoti prep checklist bhejein?",
            "क्या हम तैयारी की छोटी सूची भेजें?",
        )
    else:
        month = day(data["relationship.last_visit"]).strftime("%B")
        evening = any(
            e.path == "preferences.preferred_slots" and "evening" in str(e.value.unpack())
            for e in plan.candidate.evidence
        )
        if k == "customer_lapsed_hard" and evening:
            return say(
                "You prefer evenings. We can start there.",
                "Aapko evening slots pasand hain.",
                "आपने शाम का समय पसंद किया था।",
            ), say(
                "Would you like to check evening options again?",
                "Evening options dobara dekhna chahenge?",
                "क्या आप फिर से शाम के विकल्प जानना चाहेंगे?",
            )
        return say(
            f"Thanks for visiting us in {month}.",
            f"{month} mein aane ke liye shukriya.",
            f"{month} में आने के लिए धन्यवाद।",
        ), say(
            "Would you like help planning another visit?",
            "Agli visit plan karne mein madad chahiye?",
            "क्या अगली बार आने की योजना में मदद चाहिए?",
        )
    if choices:
        labels = " · ".join(f"{i}) {time_label(e)}" for i, e in enumerate(choices, 1))
        ask = (
            say(
                "Which works, 1 or 2?",
                "1 ya 2, kaunsa time theek rahega?",
                "कौन सा समय ठीक रहेगा, 1 या 2?",
            )
            if len(choices) == 2
            else say("Does this time work?", "Yeh time theek rahega?", "क्या यह समय ठीक रहेगा?")
        )
        return hook + " " + labels + ".", ask
    return hook, say(
        "Would you like help checking available times?",
        "Available timings check karne mein madad chahiye?",
        "क्या उपलब्ध समय जानने में मदद चाहिए?",
    )


def answer(plan):
    k = plan.intent
    if k == "appointment_tomorrow":
        return phrase(
            plan,
            "Thanks for confirming your availability. Contact the team directly if your plans change.",
            "Availability confirm karne ke liye thanks. Change ho toh team se baat karein.",
            "आने की पुष्टि के लिए धन्यवाद। बदलाव हो तो टीम से संपर्क करें।",
        )
    if k == "chronic_refill_due":
        return phrase(
            plan,
            "Contact the pharmacy directly to check availability and pickup timing. No order has been placed.",
            "Availability aur pickup time pharmacy se confirm karein. Order place nahi hua hai.",
            "उपलब्धता और लेने का समय फ़ार्मेसी से सीधे जाँचें। कोई ऑर्डर नहीं दिया गया है।",
        )
    if k == "wedding_package_followup":
        return phrase(
            plan,
            "Keep your trial notes and event time handy. Ask the salon to confirm the services, timing and written quote before paying.",
            "Trial notes aur event timing ready rakhein. Payment se pehle salon se services aur quote confirm karein.",
            "ट्रायल की जानकारी और कार्यक्रम का समय रखें। भुगतान से पहले सैलून से सेवाएँ और कीमत जाँचें।",
        )
    return phrase(
        plan,
        "Share your preferred day and time with the team for an availability check. Nothing has been booked.",
        "Team ko apna preferred din aur time batayein. Abhi booking confirm nahi hui hai.",
        "उपलब्धता जाँचने के लिए टीम को अपनी पसंद का दिन और समय बताएँ। अभी बुकिंग नहीं हुई है।",
    )

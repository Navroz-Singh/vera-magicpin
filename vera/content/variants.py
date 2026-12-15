"""Approved language fragments. Facts, template slots and actions are owned by the plan."""

from types import MappingProxyType

LANGS = ("en", "hi", "hi-en", "ta-en", "te-en", "kn-en", "mr-en")
LINES = {
    "language": (
        "I’ll use English. What would you like to know?",
        "अब मैं हिंदी में जवाब दूँगा। आप क्या जानना चाहेंगे?",
        "Hinglish mein baat karte hain. Kya jaanna chahenge?",
        "தமிழில் பேசலாம். What would you like to know?",
        "తెలుగులో మాట్లాడుకుందాం. What would you like to know?",
        "ಕನ್ನಡದಲ್ಲಿ ಮಾತಾಡೋಣ. What would you like to know?",
        "मराठीत बोलूया. What would you like to know?",
    ),
    "slot": (
        "Does this time work?",
        "क्या यह समय ठीक है?",
        "Yeh time theek rahega?",
        "இந்த நேரம் சரியா?",
        "ఈ సమయం సరిపోతుందా?",
        "ಈ ಸಮಯ ಸರಿಯೇ?",
        "ही वेळ चालेल का?",
    ),
    "slots": (
        "Which works, 1 or 2?",
        "कौन सा समय ठीक रहेगा, 1 या 2?",
        "1 ya 2, kaunsa time theek rahega?",
        "எந்த நேரம் வசதி, 1 அல்லது 2?",
        "ఏ సమయం సరిపోతుంది, 1 లేదా 2?",
        "ಯಾವ ಸಮಯ ಸೂಕ್ತ, 1 ಅಥವಾ 2?",
        "कोणती वेळ चालेल, 1 की 2?",
    ),
    "check": (
        "Want the three-step checklist?",
        "क्या तीन चरणों की चेकलिस्ट भेजूँ?",
        "Teen steps ki checklist bhejun?",
        "மூன்று படிகளின் checklist அனுப்பலாமா?",
        "మూడు దశల checklist పంపాలా?",
        "ಮೂರು ಹಂತಗಳ checklist ಕಳುಹಿಸಲೇ?",
        "तीन टप्प्यांची checklist पाठवू का?",
    ),
    "renew": (
        "Want to review the renewal details?",
        "क्या नवीनीकरण का विवरण भेजूँ?",
        "Renewal ki details bhejun?",
        "Renewal விவரங்களை அனுப்பலாமா?",
        "Renewal వివరాలు పంపాలా?",
        "Renewal ವಿವರಗಳನ್ನು ಕಳುಹಿಸಲೇ?",
        "Renewal चे तपशील पाठवू का?",
    ),
    "help": (
        "Would you like help planning another visit?",
        "क्या अगली बार आने की योजना में मदद चाहिए?",
        "Agli visit plan karne mein madad chahiye?",
        "அடுத்த வருகையைத் திட்டமிட உதவலாமா?",
        "తదుపరి సందర్శనకు సహాయం కావాలా?",
        "ಮುಂದಿನ ಭೇಟಿಗೆ ಸಹಾಯ ಬೇಕೇ?",
        "पुढील भेटीसाठी मदत हवी का?",
    ),
    "ready": (
        "Here are the details.",
        "ये रहे विवरण।",
        "Yeh rahi details.",
        "இதோ விவரங்கள்.",
        "ఇవి వివరాలు.",
        "ಇಲ್ಲಿದೆ ಮಾಹಿತಿ.",
        "हे तपशील पहा.",
    ),
    "missing": (
        "Which action should I help with next?",
        "आप किस काम में मदद चाहते हैं?",
        "Aap kis kaam mein madad chahte hain?",
        "எந்த வேலைக்கு உதவி வேண்டும்?",
        "ఏ పనికి సహాయం కావాలి?",
        "ಯಾವ ಕೆಲಸಕ್ಕೆ ಸಹಾಯ ಬೇಕು?",
        "कोणत्या कामासाठी मदत हवी आहे?",
    ),
    "concern": (
        "Nothing has been booked, purchased or published.",
        "आपकी मंज़ूरी के बिना कोई बुकिंग, खरीद या पोस्ट नहीं हुई है।",
        "Abhi koi booking, payment ya post nahi hui hai.",
        "முதலில் விவரங்களைப் பார்க்கலாம். Nothing has been booked or purchased.",
        "ముందు వివరాలు చూద్దాం. Nothing has been booked or purchased.",
        "ಮೊದಲು ವಿವರಗಳನ್ನು ನೋಡೋಣ. Nothing has been booked or purchased.",
        "आधी तपशील पाहूया. Nothing has been booked or purchased.",
    ),
    "cost": (
        "Reviewing these steps won’t authorize payment.",
        "यह जानकारी लेने से कोई भुगतान या नवीनीकरण नहीं होगा।",
        "Steps dekhne se koi payment ya renewal nahi hoga.",
        "கட்டணம் எதுவும் அங்கீகரிக்கப்படாது. Reviewing this won't start a campaign.",
        "చెల్లింపు జరగదు. Reviewing this won't start a campaign.",
        "ಪಾವತಿ ಆಗುವುದಿಲ್ಲ. Reviewing this won't start a campaign.",
        "पेमेंट होणार नाही. Reviewing this won't start a campaign.",
    ),
    "cause": (
        "The numbers alone do not prove a cause.",
        "आँकड़ों से वजह साबित नहीं होती। प्रोफ़ाइल सत्यापन और संपर्क जानकारी की जाँच कर सकते हैं।",
        "Numbers se wajah confirm nahi hoti. Profile verification aur contact details check kar sakte hain.",
        "காரணம் உறுதியாகத் தெரியவில்லை. Check the listing and contact details.",
        "కారణం స్పష్టంగా లేదు. Check the listing and contact details.",
        "ಕಾರಣ ಖಚಿತವಾಗಿಲ್ಲ. Check the listing and contact details.",
        "कारण निश्चित नाही. Check the listing and contact details.",
    ),
}
APPROVED = MappingProxyType(
    {
        (key, lang): value
        for key, values in LINES.items()
        for lang, value in zip(LANGS, values, strict=True)
    }
)

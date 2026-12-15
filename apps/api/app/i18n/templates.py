"""Static citizen-facing strings (spec 4.2): the LLM never composes a statement of fact to the citizen.
M4 adds the notification templates of spec 10.4."""
from __future__ import annotations

INTAKE = {
    # Shown instead of an AI summary when the AI could not process the message (R7).
    "AI_UNAVAILABLE_SUMMARY": {
        "en": "Automatic processing is not available right now. An officer will read your complaint exactly as you "
              "wrote it. Please check the details below and confirm.",
        "hi": "अभी स्वचालित प्रक्रिया उपलब्ध नहीं है। एक अधिकारी आपकी शिकायत आपके ही शब्दों में पढ़ेंगे। "
              "कृपया नीचे दी गई जानकारी जाँचें और पुष्टि करें।",
        "mr": "सध्या स्वयंचलित प्रक्रिया उपलब्ध नाही. अधिकारी तुमची तक्रार तुमच्याच शब्दांत वाचतील. "
              "कृपया खालील माहिती तपासा आणि पुष्टी करा.",
    },
    # Used only if the AI reports missing details but gives no question.
    "CLARIFY_DEFAULT": {
        "en": "Please tell us a little more: what is the problem, and where is it?",
        "hi": "कृपया थोड़ा और बताएँ: समस्या क्या है, और कहाँ है?",
        "mr": "कृपया थोडी अधिक माहिती द्या: समस्या काय आहे आणि कुठे आहे?",
    },
}


def intake_text(key: str, language: str) -> str:
    return INTAKE[key].get(language) or INTAKE[key]["en"]

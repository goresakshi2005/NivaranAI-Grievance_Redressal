"""Static citizen-facing strings (spec 4.2): the LLM never composes a statement of fact to the citizen.
Slots are filled from the database only."""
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


# Notification templates (spec 10.4). Slots: {ticket_id}, {department}, {sla_days}, {status}.
NOTIFICATIONS = {
    "TICKET_RECEIVED_UNDER_REVIEW": {
        "en": "Your complaint {ticket_id} has been received. A grievance officer will review it personally.",
        "hi": "आपकी शिकायत {ticket_id} मिल गई है। एक शिकायत अधिकारी स्वयं इसे देखेंगे।",
        "mr": "तुमची तक्रार {ticket_id} मिळाली आहे. तक्रार अधिकारी स्वतः ती पाहतील.",
    },
    "TICKET_ASSIGNED": {
        "en": "Your complaint {ticket_id} has been sent to {department}. Expected time: {sla_days} days. "
              "You can follow the status in the app.",
        "hi": "आपकी शिकायत {ticket_id} {department} को भेजी गई है। अपेक्षित समय: {sla_days} दिन। "
              "आप ऐप में स्थिति देख सकते हैं।",
        "mr": "तुमची तक्रार {ticket_id} {department} कडे पाठवली आहे. अपेक्षित कालावधी {sla_days} दिवस. "
              "स्थिती अ‍ॅपमध्ये पाहू शकता.",
    },
    "TICKET_IN_PROGRESS": {
        "en": "Work has started on your complaint {ticket_id}.",
        "hi": "आपकी शिकायत {ticket_id} पर काम शुरू हो गया है।",
        "mr": "तुमच्या तक्रारीवर ({ticket_id}) काम सुरू झाले आहे.",
    },
    "RESOLUTION_PROPOSED": {
        "en": "Your complaint {ticket_id} is reported as resolved. Please open the app and confirm whether it is fixed.",
        "hi": "आपकी शिकायत {ticket_id} हल होने की सूचना मिली है। कृपया ऐप खोलकर पुष्टि करें कि समस्या ठीक हुई है या नहीं।",
        "mr": "तुमची तक्रार {ticket_id} सोडवली असल्याचे कळवले आहे. कृपया अ‍ॅप उघडून समस्या सुटली आहे का याची पुष्टी करा.",
    },
    "TICKET_CLOSED": {
        "en": "Your complaint {ticket_id} is closed. Thank you for confirming.",
        "hi": "आपकी शिकायत {ticket_id} बंद कर दी गई है। पुष्टि के लिए धन्यवाद।",
        "mr": "तुमची तक्रार {ticket_id} बंद करण्यात आली आहे. पुष्टी केल्याबद्दल धन्यवाद.",
    },
    "CONFIRM_REMINDER": {
        "en": "Reminder: your complaint {ticket_id} was reported as resolved. Please open the app and tell us whether it is fixed.",
        "hi": "याद दिलाना: आपकी शिकायत {ticket_id} हल होने की सूचना मिली थी। कृपया ऐप खोलकर बताइए कि समस्या ठीक हुई या नहीं।",
        "mr": "आठवण: तुमची तक्रार {ticket_id} सोडवली असल्याचे कळवले होते. कृपया अ‍ॅप उघडून समस्या सुटली का ते सांगा.",
    },
    "TICKET_CLOSED_NO_REPLY": {
        "en": "Your complaint {ticket_id} was closed by an officer because we did not hear back from you. If the problem is not fixed, please file it again and mention this number.",
        "hi": "आपकी ओर से उत्तर न मिलने के कारण अधिकारी ने शिकायत {ticket_id} बंद कर दी है। यदि समस्या ठीक नहीं हुई है, तो कृपया इसे दोबारा दर्ज करें और यह क्रमांक बताएँ।",
        "mr": "तुमच्याकडून उत्तर न आल्यामुळे अधिकाऱ्यांनी तक्रार {ticket_id} बंद केली आहे. समस्या सुटली नसेल, तर कृपया ती पुन्हा नोंदवा आणि हा क्रमांक सांगा.",
    },
    "TICKET_REOPENED": {
        "en": "Your complaint {ticket_id} has been reopened and sent to an officer.",
        "hi": "आपकी शिकायत {ticket_id} फिर से खोली गई है और अधिकारी को भेजी गई है।",
        "mr": "तुमची तक्रार {ticket_id} पुन्हा उघडली असून अधिकाऱ्यांकडे पाठवली आहे.",
    },
    "TICKET_ESCALATED": {
        "en": "Your complaint {ticket_id} has been escalated to prevent delay.",
        "hi": "देरी रोकने के लिए आपकी शिकायत {ticket_id} उच्च स्तर पर भेजी गई है।",
        "mr": "विलंब टाळण्यासाठी तुमची तक्रार {ticket_id} वरिष्ठ स्तरावर पाठवली आहे.",
    },
    "DUPLICATE_LINKED": {
        "en": "Your complaint is linked to a larger issue in your area. It keeps its own number {ticket_id}.",
        "hi": "आपकी शिकायत आपके इलाके की एक बड़ी समस्या से जुड़ी है। इसका अपना क्रमांक {ticket_id} बना रहेगा।",
        "mr": "तुमची तक्रार तुमच्या परिसरातील मोठ्या समस्येशी जोडली आहे. तिचा स्वतःचा क्रमांक {ticket_id} कायम राहील.",
    },
}

# Used instead of the department name when the citizen's identity is protected: the name itself can reveal the topic.
NEUTRAL_DEPARTMENT = {"en": "the responsible department", "hi": "संबंधित विभाग", "mr": "संबंधित विभाग"}

DEFAULT_RESOLUTION = {
    "en": "Work reported as complete by: {department}.",
    "hi": "काम पूरा होने की सूचना देने वाला विभाग: {department}।",
    "mr": "काम पूर्ण झाल्याचे कळवणारा विभाग: {department}.",
}


def localized(table: dict[str, str], language: str, **slots: object) -> str:
    return (table.get(language) or table["en"]).format(**slots)


# Static parts of the "why was it sent here?" card, used when the AI may not or cannot write it. Every sentence is true
# on its own; the code picks those that apply.
WHY = {
    "MATCHED": {
        "en": "Your complaint was matched to the official category \"{category}\".",
        "hi": "आपकी शिकायत को आधिकारिक श्रेणी \"{category}\" में रखा गया है।",
        "mr": "तुमची तक्रार \"{category}\" या अधिकृत प्रकारात नोंदवली आहे.",
    },
    "SENT": {
        "en": "That category is handled by {department}, so it was sent there.",
        "hi": "यह श्रेणी {department} देखता है, इसलिए इसे वहाँ भेजा गया है।",
        "mr": "हा प्रकार {department} पाहतो, म्हणून ती तिथे पाठवली आहे.",
    },
    "OFFICER": {
        "en": "A grievance officer checks it personally. Reason: {reason}",
        "hi": "एक शिकायत अधिकारी स्वयं इसे देखते हैं। कारण: {reason}",
        "mr": "तक्रार अधिकारी स्वतः ती पाहतात. कारण: {reason}",
    },
    "SLA": {
        "en": "The time set for this kind of complaint is {sla_days} days.",
        "hi": "इस तरह की शिकायत के लिए तय समय {sla_days} दिन है।",
        "mr": "अशा तक्रारीसाठी ठरलेला कालावधी {sla_days} दिवस आहे.",
    },
    "SIMILAR": {
        "en": "{count} similar past cases were found to help the officer.",
        "hi": "अधिकारी की मदद के लिए ऐसे {count} पुराने मामले मिले।",
        "mr": "अधिकाऱ्यांच्या मदतीसाठी अशी {count} जुनी प्रकरणे सापडली.",
    },
}

# Plain words for the main policy rule. R1 to R3 stay general on purpose: the card may be read by someone else at home.
WHY_REASON = {
    "R0_NO_CATEGORY": {
        "en": "no official category could be chosen automatically.",
        "hi": "कोई आधिकारिक श्रेणी अपने आप तय नहीं हो सकी।",
        "mr": "अधिकृत प्रकार आपोआप ठरवता आला नाही.",
    },
    "R1_SENSITIVE": {
        "en": "complaints of this kind are always handled by a person.",
        "hi": "इस तरह की शिकायतें हमेशा कोई व्यक्ति ही देखता है।",
        "mr": "अशा तक्रारी नेहमी व्यक्तीच हाताळते.",
    },
    "R4_LOW_CONFIDENCE": {
        "en": "the system was not sure enough about the category.",
        "hi": "सिस्टम को श्रेणी के बारे में पूरा भरोसा नहीं था।",
        "mr": "प्रणालीला प्रकाराबद्दल पुरेशी खात्री नव्हती.",
    },
    "R5_RISK_SIGNAL": {
        "en": "the complaint mentions a possible risk to a person.",
        "hi": "शिकायत में किसी व्यक्ति को संभावित खतरे का उल्लेख है।",
        "mr": "तक्रारीत एखाद्या व्यक्तीला संभाव्य धोक्याचा उल्लेख आहे.",
    },
    "R6_DISPUTE_REOPENED": {
        "en": "you told us that the problem is not fixed.",
        "hi": "आपने बताया कि समस्या ठीक नहीं हुई है।",
        "mr": "समस्या सुटलेली नाही असे तुम्ही कळवले.",
    },
    "R7_LLM_UNAVAILABLE": {
        "en": "automatic processing was not available.",
        "hi": "स्वचालित प्रक्रिया उपलब्ध नहीं थी।",
        "mr": "स्वयंचलित प्रक्रिया उपलब्ध नव्हती.",
    },
    "R8_PROMPT_INJECTION": {
        "en": "part of the text needs to be read by a person.",
        "hi": "लिखे हुए कुछ हिस्से को किसी व्यक्ति द्वारा पढ़ना ज़रूरी है।",
        "mr": "मजकुराचा काही भाग व्यक्तीने वाचणे आवश्यक आहे.",
    },
}
WHY_REASON["R2_IDENTITY_HIDING"] = WHY_REASON["R3_AUTO_NOT_ALLOWED"] = WHY_REASON["R1_SENSITIVE"]
WHY_REASON["R_AUTO_OK"] = {
    "en": "one step needed a person's attention.",
    "hi": "एक चरण पर किसी व्यक्ति का ध्यान ज़रूरी था।",
    "mr": "एका टप्प्यावर व्यक्तीचे लक्ष आवश्यक होते.",
}

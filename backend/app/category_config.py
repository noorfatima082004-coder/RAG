from typing import Any

CATEGORIES: list[dict[str, str]] = [
    {"id": "boutique", "name": "Boutique / Clothing", "description": "Share your collection, sizes, policies, and store details.", "icon": "✳"},
    {"id": "cosmetics", "name": "Cosmetics / Skincare", "description": "Help customers find products, brands, and store information.", "icon": "◉"},
    {"id": "agency", "name": "Freelancer / Agency", "description": "Explain your services, skills, and project process.", "icon": "⌘"},
    {"id": "clinic", "name": "Doctor / Clinic", "description": "Answer verified questions about your clinic and appointments.", "icon": "＋"},
]

COMMON_FIELDS = [
    {"name": "business_name", "label": "Business name", "type": "text", "required": True},
    {"name": "description", "label": "What does your business do?", "type": "textarea", "required": True},
    {"name": "location", "label": "Location", "type": "text", "required": True},
    {"name": "working_hours", "label": "Working hours", "type": "text", "required": False},
    {"name": "contact", "label": "Contact information", "type": "text", "required": True},
]

DETAILS: dict[str, list[dict[str, Any]]] = {
    "boutique": [
        {"name": "clothing_types", "label": "What types of clothing do you sell?", "type": "textarea", "required": True},
        {"name": "stitching", "label": "Stitched, unstitched or both?", "type": "text", "required": True},
        {"name": "delivery_returns", "label": "Delivery and return policies", "type": "textarea", "required": True},
        {"name": "payment_methods", "label": "Payment methods", "type": "text", "required": True},
    ],
    "cosmetics": [
        {"name": "product_types", "label": "What types of products do you sell?", "type": "textarea", "required": True},
        {"name": "brands", "label": "Which brands do you offer?", "type": "textarea", "required": True},
        {"name": "delivery_returns", "label": "Delivery and return policies", "type": "textarea", "required": True},
        {"name": "payment_methods", "label": "Payment methods", "type": "text", "required": True},
    ],
    "agency": [
        {"name": "services", "label": "What services do you provide?", "type": "textarea", "required": True},
        {"name": "skills", "label": "What are your main skills?", "type": "textarea", "required": True},
        {"name": "experience", "label": "What is your experience?", "type": "textarea", "required": True},
        {"name": "delivery_process", "label": "What is your project delivery process?", "type": "textarea", "required": True},
        {"name": "client_contact", "label": "How can clients contact you?", "type": "text", "required": True},
    ],
    "clinic": [
        {"name": "doctor_name", "label": "Doctor's name", "type": "text", "required": True},
        {"name": "specialization", "label": "Medical specialization", "type": "text", "required": True},
        {"name": "qualifications", "label": "Qualifications", "type": "text", "required": True},
        {"name": "clinic_address", "label": "Clinic address", "type": "text", "required": True},
        {"name": "consultation_timings", "label": "Consultation timings", "type": "text", "required": True},
        {"name": "consultation_fee", "label": "Consultation fee", "type": "text", "required": False},
        {"name": "appointment_procedure", "label": "Appointment procedure", "type": "textarea", "required": True},
    ],
}

def get_form(category_id: str) -> dict[str, Any] | None:
    if category_id not in DETAILS:
        return None
    return {"category_id": category_id, "fields": COMMON_FIELDS + DETAILS[category_id]}

# claim_engine.py

import fitz
import re
from datetime import datetime

# ---------- Helpers ----------

def is_valid_date(mm, dd, yy):
    try:
        datetime(int("20" + yy), int(mm), int(dd))
        return True
    except Exception:
        return False


def is_valid_npi(npi):
    if not re.fullmatch(r"\d{10}", npi):
        return False

    digits = [int(d) for d in npi]
    total = 0
    for i, d in enumerate(reversed(digits)):
        if i % 2 == 1:
            d = d * 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


def validate_cpt_format(code):
    if not code or len(code) != 5:
        return False
    if code.isdigit():
        return True
    if re.match(r"^[A-Z][0-9]{4}$", code):
        return True
    return False

# ---------- FIELD_MAP ----------

FIELD_MAP = {}
PAD = 3

def pad(rect):
    x0, y0, x1, y1 = rect
    return (x0 - PAD, y0 - PAD, x1 + PAD, y1 + PAD)

FIELD_MAP.update({
    "insured_id": pad((377.93, 105.56, 434.08, 118.86)),
    "patient_name": pad((25.93, 128.56, 421.85, 143.86)),
    "patient_street": pad((25.93, 151.56, 442.31, 164.96)),
    "patient_city":  pad((25.93, 176.56, 561.15, 189.86)),
    "patient_state": pad((25.93, 176.56, 561.15, 189.86)),
    "patient_zip": pad((25.93, 201.94, 552.47, 215.86)),
    "patient_phone_area": pad((25.93, 201.94, 552.47, 215.86)),
    "patient_phone_number": pad((25.93, 201.94, 552.47, 215.86)),
    "insured_policy_number": pad((25.93, 247.94, 61.51, 261.24)),
    "insured_plan_name": pad((26.40, 320.57, 118.11, 333.88)),
    "current_illness_mm": pad((30.37, 395.56, 92.09, 408.86)),
    "current_illness_dd": pad((30.37, 395.56, 92.09, 408.86)),
    "current_illness_yy": pad((30.37, 395.56, 92.09, 408.86)),
    "diagnosis_1": pad((34.77, 466.58, 154.64, 480.71)),
    "diagnosis_2": pad((34.77, 466.58, 154.64, 480.71)),
    "provider_rendering_id": pad((375.93, 490.19, 428.93, 502.68)),
    "facility_street": pad((178.60, 717.55, 428.85, 727.52)),
    "facility_location": pad((179.16, 729.55, 432.74, 739.52)),
    "provider_taxonomy": pad((381.80, 742.39, 440.73, 755.70)),
})

# ---------- Extraction ----------

def extract_blocks(pdf_path):
    doc = fitz.open(pdf_path)
    page = doc[0]
    blocks = []
    for b in page.get_text("blocks"):
        x0, y0, x1, y1, text, *_ = b
        blocks.append({"text": text.strip(), "rect": (x0, y0, x1, y1)})
    return blocks


def in_region(block_rect, region_rect):
    x0, y0, x1, y1 = block_rect
    rx0, ry0, rx1, ry1 = region_rect
    return (x0 >= rx0 and y0 >= ry0 and x1 <= rx1 and y1 <= ry1)

def split_diagnosis_block(text):
    lines = [l.strip() for l in text.split("\n") if l.strip()]
    return lines

def extract_fields(pdf_path):
    blocks = extract_blocks(pdf_path)
    data = {}

    for key, region in FIELD_MAP.items():
        for b in blocks:
            if in_region(b["rect"], region):

                # --- Diagnosis block splitting ---
                if key.startswith("diagnosis_"):
                    lines = split_diagnosis_block(b["text"])
                    index = int(key.split("_")[1]) - 1
                    if index < len(lines):
                        data[key] = lines[index]
                    else:
                        data[key] = ""
                else:
                    data[key] = b["text"].strip()

                break

    return data

# ---------- Service lines ----------

def parse_service_line_block(text):
    parts = text.split("\n")
    if len(parts) != 12:
        return None
    return {
        "from_mm": parts[0],
        "from_dd": parts[1],
        "from_yy": parts[2],
        "to_mm": parts[3],
        "to_dd": parts[4],
        "to_yy": parts[5],
        "pos": parts[6],
        "cpt": parts[7],
        "diag_ptr": parts[8],
        "charge": parts[9],
        "units": parts[10],
        "rendering_npi": parts[11],
    }


def extract_service_line_blocks(blocks):
    service_line_blocks = []
    for b in blocks:
        x0, y0, x1, y1 = b["rect"]
        if 535 <= y0 <= 570:
            service_line_blocks.append(b["text"])
    return service_line_blocks


def build_service_lines_from_blocks(blocks):
    service_lines = []
    for block_text in extract_service_line_blocks(blocks):
        sl = parse_service_line_block(block_text)
        if sl:
            service_lines.append(sl)
    return service_lines

# ---------- Payer + validation ----------

def detect_payer(data):
    plan = data.get("insured_plan_name", "").lower()
    policy = data.get("insured_policy_number", "").lower()
    if "medicare" in plan or policy.startswith("m"):
        return "medicare"
    if "medicaid" in plan or policy.startswith("x"):
        return "medicaid"
    if "blue" in plan or "bcbs" in plan or "bluecross" in plan:
        return "bcbs"
    return "commercial"

def validate_required_fields(data, errors):    
    """
    Validate that all required CMS-1500 fields are present and non-empty.
    """

    # -------------------------
    # Patient / Insured Fields
    # -------------------------
    required_patient_fields = {
        "patient_name": "Patient Name",
        "patient_street": "Patient Street Address",
        "patient_city": "Patient City",
        "patient_state": "Patient State",
        "patient_zip": "Patient ZIP Code",
        "insured_policy_number": "Policy Number",
        "insured_plan_name": "Insurance Plan Name",
    }

    for key, label in required_patient_fields.items():
        if not data.get(key):
            errors.append(f"Missing required field: {label}.")

    # -------------------------
    # Diagnosis Fields
    # -------------------------
    if not data.get("diagnosis_1"):
        errors.append("At least one diagnosis code is required (Diagnosis 1).")

    # -------------------------
    # Illness Date
    # -------------------------
    if not data.get("current_illness_mm") or not data.get("current_illness_dd") or not data.get("current_illness_yy"):
        errors.append("Missing required field: Date of Current Illness (Box 14).")

    # -------------------------
    # Provider Fields
    # -------------------------
    if not data.get("provider_rendering_id"):
        errors.append("Missing required field: Rendering Provider ID.")

    if not data.get("provider_taxonomy"):
        errors.append("Missing required field: Provider Taxonomy Code.")

    # -------------------------
    # Service Lines
    # -------------------------
    service_lines = data.get("service_lines", [])

    if not service_lines:
        errors.append("No service lines found — at least one service line is required.")
        return  # No need to check further if none exist

    for i, sl in enumerate(service_lines, start=1):
        required_sl_fields = {
            "from_mm": "From Date (MM)",
            "from_dd": "From Date (DD)",
            "from_yy": "From Date (YY)",
            "to_mm": "To Date (MM)",
            "to_dd": "To Date (DD)",
            "to_yy": "To Date (YY)",
            "pos": "Place of Service",
            "cpt": "CPT/HCPCS Code",
            "diag_ptr": "Diagnosis Pointer",
            "charge": "Charge Amount",
            "units": "Units",
            "rendering_npi": "Rendering Provider NPI",
        }

        for key, label in required_sl_fields.items():
            if not sl.get(key):
                errors.append(f"Line {i}: Missing required field: {label}.")

def validate_icd10(data, errors):
    """
    Validate ICD-10 diagnosis codes using official formatting rules:
    - Starts with a letter (A–Z except U)
    - Followed by 2 digits
    - Optional decimal + 1–4 alphanumeric characters
    - Total length 3–7 characters
    """

    icd_pattern = r"^[A-TV-Z][0-9][0-9A-Z](\.[0-9A-Z]{1,4})?$"

    # Collect all diagnosis fields you support
    diagnosis_fields = [
        "diagnosis_1",
        "diagnosis_2",
        "diagnosis_3",
        "diagnosis_4",
    ]

    for field in diagnosis_fields:
        code = data.get(field, "").strip()
        if not code:
            continue  # empty fields handled by required-fields module

        # Validate ICD-10 format
        if not re.match(icd_pattern, code):
            errors.append(f"Diagnosis code '{code}' is not a valid ICD-10 format.")

def validate_cpt_pos_rules(data, errors):
    """
    Validate CPT–POS compatibility based on common payer rules.
    These rules prevent denials caused by incompatible combinations.
    """

    # -------------------------
    # Rule sets
    # -------------------------

    # Office E/M visits
    office_em = {str(c) for c in range(99202, 99216)}
    office_em_pos = {"11", "19", "22"}

    # Preventive visits
    preventive = {str(c) for c in range(99381, 99398)}
    preventive_pos = {"11", "22"}

    # Telehealth
    telehealth_pos = {"02"}
    telehealth_cpts = {
        "99212", "99213", "99214", "99215",
        "99421", "99422", "99423",
        "99441", "99442", "99443",
        "G2012", "G2252"
    }

    # Home visits
    home_visit_cpts = {str(c) for c in range(99341, 99351)}
    home_visit_pos = {"12"}

    # Facility-based procedures (example)
    facility_pos = {"21", "22", "23"}

    # -------------------------
    # Apply rules to each service line
    # -------------------------
    for i, sl in enumerate(data.get("service_lines", []), start=1):
        cpt = sl["cpt"]
        pos = sl["pos"]

        # Office E/M
        if cpt in office_em and pos not in office_em_pos:
            errors.append(
                f"Line {i}: CPT {cpt} must use POS 11, 19, or 22 (office E/M rule)."
            )

        # Preventive visits
        if cpt in preventive and pos not in preventive_pos:
            errors.append(
                f"Line {i}: CPT {cpt} must use POS 11 or 22 (preventive visit rule)."
            )

        # Telehealth
        if pos in telehealth_pos and cpt not in telehealth_cpts:
            errors.append(
                f"Line {i}: POS 02 (telehealth) requires a telehealth-eligible CPT. '{cpt}' is not allowed."
            )

        # Home visits
        if cpt in home_visit_cpts and pos not in home_visit_pos:
            errors.append(
                f"Line {i}: CPT {cpt} must use POS 12 (home visit rule)."
            )

        # Facility-based CPTs (example rule)
        if cpt.startswith("1") and pos not in facility_pos:
            errors.append(
                f"Line {i}: CPT {cpt} appears to be a facility-based procedure and typically requires POS 21, 22, or 23."
            )

def validate_medical_necessity(data, errors):
    """
    Validate CPT ↔ ICD-10 medical necessity relationships.
    These rules prevent denials caused by incompatible diagnosis codes.
    """

    # Extract diagnosis codes
    dx = {
        "diagnosis_1": data.get("diagnosis_1", "").strip(),
        "diagnosis_2": data.get("diagnosis_2", "").strip(),
        "diagnosis_3": data.get("diagnosis_3", "").strip(),
        "diagnosis_4": data.get("diagnosis_4", "").strip(),
    }

    dx_values = {d for d in dx.values() if d}

    # -------------------------
    # Rule Sets
    # -------------------------

    # E/M visits require valid symptom or condition diagnoses
    em_cpts = {str(c) for c in range(99202, 99216)}
    em_dx_prefixes = {
        "R",  # Symptoms
        "M",  # Musculoskeletal
        "J",  # Respiratory
        "K",  # GI
        "N",  # GU
        "G",  # Neurological
        "I",  # Cardiovascular
        "F",  # Mental health
        "Z",  # Preventive / general exam
    }

    # Preventive visits require Z-codes
    preventive_cpts = {str(c) for c in range(99381, 99398)}
    preventive_dx_prefix = "Z"

    # Cardiology procedures require cardiac diagnoses
    cardiology_cpts = {"93000", "93005", "93010"}
    cardiology_dx_prefixes = {"I", "R07"}  # Chest pain, cardiac conditions

    # Respiratory procedures
    resp_cpts = {"94010", "94060", "94640"}
    resp_dx_prefixes = {"J", "R05", "R06"}  # Cough, SOB, respiratory issues

    # Musculoskeletal procedures
    ms_cpts = {"20550", "20551", "20610"}
    ms_dx_prefixes = {"M"}  # Musculoskeletal

    # Neurology procedures
    neuro_cpts = {"95810", "95811", "95970"}
    neuro_dx_prefixes = {"G", "R56"}  # Seizures, neuro disorders

    # -------------------------
    # Apply rules to each service line
    # -------------------------
    for i, sl in enumerate(data.get("service_lines", []), start=1):
        cpt = sl["cpt"]
        diag_ptr = sl["diag_ptr"]

        # Resolve diagnosis pointer
        try:
            diag_index = int(diag_ptr)
            diag_code = dx.get(f"diagnosis_{diag_index}", "")
        except:
            diag_code = ""

        # Skip if no diagnosis
        if not diag_code:
            continue

        # E/M medical necessity
        if cpt in em_cpts:
            if not any(diag_code.startswith(prefix) for prefix in em_dx_prefixes):
                errors.append(
                    f"Line {i}: CPT {cpt} requires a symptom/condition diagnosis. "
                    f"Diagnosis '{diag_code}' is not medically necessary for E/M."
                )

        # Preventive visits
        if cpt in preventive_cpts:
            if not diag_code.startswith(preventive_dx_prefix):
                errors.append(
                    f"Line {i}: CPT {cpt} requires a preventive Z-code. "
                    f"Diagnosis '{diag_code}' is not valid for preventive services."
                )

        # Cardiology
        if cpt in cardiology_cpts:
            if not any(diag_code.startswith(prefix) for prefix in cardiology_dx_prefixes):
                errors.append(
                    f"Line {i}: CPT {cpt} requires a cardiac-related diagnosis. "
                    f"Diagnosis '{diag_code}' is not medically necessary."
                )

        # Respiratory
        if cpt in resp_cpts:
            if not any(diag_code.startswith(prefix) for prefix in resp_dx_prefixes):
                errors.append(
                    f"Line {i}: CPT {cpt} requires a respiratory-related diagnosis. "
                    f"Diagnosis '{diag_code}' is not medically necessary."
                )

        # Musculoskeletal
        if cpt in ms_cpts:
            if not any(diag_code.startswith(prefix) for prefix in ms_dx_prefixes):
                errors.append(
                    f"Line {i}: CPT {cpt} requires a musculoskeletal diagnosis. "
                    f"Diagnosis '{diag_code}' is not medically necessary."
                )

        # Neurology
        if cpt in neuro_cpts:
            if not any(diag_code.startswith(prefix) for prefix in neuro_dx_prefixes):
                errors.append(
                    f"Line {i}: CPT {cpt} requires a neurological diagnosis. "
                    f"Diagnosis '{diag_code}' is not medically necessary."
                )

def validate_medicare(data, errors):
    valid_pos = {"11", "22", "23", "31", "32", "50", "72"}
    for i, sl in enumerate(data.get("service_lines", []), start=1):
        if sl["pos"] not in valid_pos:
            errors.append(f"Line {i}: POS '{sl['pos']}' is not valid for Medicare.")
        if float(sl["charge"]) <= 0:
            errors.append(f"Line {i}: Charge must be > 0 for Medicare.")
        if int(sl["units"]) <= 0:
            errors.append(f"Line {i}: Units must be > 0 for Medicare.")

def validate_medicaid(data, errors):
    valid_pos = {str(i).zfill(2) for i in range(1, 100)}
    for i, sl in enumerate(data.get("service_lines", []), start=1):
        if sl["pos"] not in valid_pos:
            errors.append(f"Line {i}: POS '{sl['pos']}' is not valid for Medicaid.")
        if not sl["diag_ptr"].isdigit() or not (1 <= int(sl["diag_ptr"]) <= 4):
            errors.append(f"Line {i}: Diagnosis pointer must be 1–4 for Medicaid.")

def validate_bcbs(data, errors):
    for i, sl in enumerate(data.get("service_lines", []), start=1):
        if sl["pos"] not in {"11", "22", "23"}:
            errors.append(f"Line {i}: POS '{sl['pos']}' is not accepted by BCBS.")
        if float(sl["charge"]) <= 0:
            errors.append(f"Line {i}: Charge must be > 0 for BCBS.")
        if int(sl["units"]) <= 0:
            errors.append(f"Line {i}: Units must be > 0 for BCBS.")

def validate_provider_rules(data, errors):
    """
    Validate provider-level rules:
    - Rendering NPI must be Type 1 (individual)
    - Billing NPI must be Type 2 (organization)
    - Rendering NPI must be present on every service line
    - Billing NPI must be present at claim level
    - Rendering NPI cannot equal Billing NPI
    - Taxonomy must be valid and CPT-compatible
    """

    # -------------------------
    # Extract provider fields
    # -------------------------
    rendering_id = data.get("provider_rendering_id", "").strip()
    taxonomy = data.get("provider_taxonomy", "").strip()
    billing_npi = data.get("billing_npi", "").strip()  # optional if you add it later

    # -------------------------
    # 1. Rendering NPI must be Type 1 (individual)
    # -------------------------
    # Type 1 NPIs start with 1 or 2 (not guaranteed, but widely true)
    if rendering_id:
        if not rendering_id[0] in {"1", "2"}:
            errors.append(
                f"Rendering NPI '{rendering_id}' appears invalid for an individual provider (Type 1 required)."
            )

    # -------------------------
    # 2. Billing NPI must be Type 2 (organization)
    # -------------------------
    if billing_npi:
        if not billing_npi[0] in {"3", "4", "5"}:
            errors.append(
                f"Billing NPI '{billing_npi}' appears invalid for an organization (Type 2 required)."
            )

    # -------------------------
    # 3. Rendering NPI must not equal Billing NPI
    # -------------------------
    if billing_npi and rendering_id and billing_npi == rendering_id:
        errors.append("Rendering NPI cannot be the same as Billing NPI.")

    # -------------------------
    # 4. Rendering NPI must be present on every service line
    # -------------------------
    for i, sl in enumerate(data.get("service_lines", []), start=1):
        if not sl.get("rendering_npi"):
            errors.append(f"Line {i}: Missing Rendering Provider NPI.")

    # -------------------------
    # 5. Taxonomy format validation
    # -------------------------
    # Valid taxonomy = 10 characters, alphanumeric
    if taxonomy:
        if len(taxonomy) != 10 or not taxonomy.isalnum():
            errors.append(
                f"Provider taxonomy '{taxonomy}' is not a valid 10-character taxonomy code."
            )

    # -------------------------
    # 6. Taxonomy ↔ CPT compatibility
    # -------------------------
    # Example mappings
    em_taxonomies = {"207Q00000X", "207R00000X", "207V00000X"}  # Family, Internal, Preventive
    psych_taxonomies = {"103T00000X", "2084P0800X"}
    cardio_taxonomies = {"207RC0000X"}
    ortho_taxonomies = {"207X00000X"}

    for i, sl in enumerate(data.get("service_lines", []), start=1):
        cpt = sl["cpt"]

        # E/M visits
        if cpt.startswith("992") and taxonomy not in em_taxonomies:
            errors.append(
                f"Line {i}: CPT {cpt} requires a primary care/internal medicine taxonomy. '{taxonomy}' is not compatible."
            )

        # Psych codes
        if cpt.startswith("908") and taxonomy not in psych_taxonomies:
            errors.append(
                f"Line {i}: CPT {cpt} requires a behavioral health taxonomy. '{taxonomy}' is not compatible."
            )

        # Cardiology
        if cpt in {"93000", "93005", "93010"} and taxonomy not in cardio_taxonomies:
            errors.append(
                f"Line {i}: CPT {cpt} requires a cardiology taxonomy. '{taxonomy}' is not compatible."
            )

        # Orthopedic injections
        if cpt in {"20550", "20551", "20610"} and taxonomy not in ortho_taxonomies:
            errors.append(
                f"Line {i}: CPT {cpt} requires an orthopedic taxonomy. '{taxonomy}' is not compatible."
            )

def detect_payer(data):
    payer_name = data.get("insured_plan_name", "").lower()

    if "aetna" in payer_name:
        return "aetna"
    if "cigna" in payer_name:
        return "cigna"
    if "united" in payer_name or "uhc" in payer_name:
        return "uhc"
    if "tricare" in payer_name:
        return "tricare"

    return "generic"

def validate_aetna(data, errors):
    """
    Aetna-specific rules:
    - Telehealth requires modifier 95
    - POS 02 must be paired with telehealth CPTs
    - Certain CPTs require taxonomy match
    """

    telehealth_cpts = {
        "99212", "99213", "99214", "99215",
        "99421", "99422", "99423",
        "99441", "99442", "99443",
        "G2012", "G2252"
    }

    for i, sl in enumerate(data.get("service_lines", []), start=1):
        cpt = sl["cpt"]
        pos = sl["pos"]
        mod = sl.get("modifier", "")

        # Telehealth must have modifier 95
        if pos == "02" and mod != "95":
            errors.append(
                f"Line {i}: Aetna requires modifier 95 for telehealth services (POS 02)."
            )

        # Telehealth CPT required
        if pos == "02" and cpt not in telehealth_cpts:
            errors.append(
                f"Line {i}: Aetna requires telehealth-eligible CPTs for POS 02. '{cpt}' is not allowed."
            )

def validate_cigna(data, errors):
    """
    Cigna-specific rules:
    - Preventive visits require Z-codes
    - E/M visits require symptom/condition diagnoses
    """

    preventive_cpts = {str(c) for c in range(99381, 99398)}
    em_cpts = {str(c) for c in range(99202, 99216)}

    dx1 = data.get("diagnosis_1", "")

    for i, sl in enumerate(data.get("service_lines", []), start=1):
        cpt = sl["cpt"]

        # Preventive visits require Z-codes
        if cpt in preventive_cpts and not dx1.startswith("Z"):
            errors.append(
                f"Line {i}: Cigna requires a preventive Z-code for CPT {cpt}."
            )

        # E/M visits require symptom/condition diagnoses
        if cpt in em_cpts and dx1.startswith("Z"):
            errors.append(
                f"Line {i}: Cigna does not accept Z-codes for E/M visits (CPT {cpt})."
            )

def validate_uhc(data, errors):
    """
    UHC-specific rules:
    - POS 11 requires in-person E/M CPTs
    - Telehealth requires POS 02 or 10
    - Modifier GT is not accepted (UHC uses 95)
    """

    telehealth_cpts = {
        "99212", "99213", "99214", "99215",
        "99421", "99422", "99423",
        "99441", "99442", "99443",
        "G2012", "G2252"
    }

    for i, sl in enumerate(data.get("service_lines", []), start=1):
        cpt = sl["cpt"]
        pos = sl["pos"]
        mod = sl.get("modifier", "")

        # UHC does NOT accept modifier GT
        if mod == "GT":
            errors.append(
                f"Line {i}: UHC does not accept modifier GT. Use modifier 95 for telehealth."
            )

        # Telehealth must use POS 02 or 10
        if cpt in telehealth_cpts and pos not in {"02", "10"}:
            errors.append(
                f"Line {i}: UHC requires POS 02 or 10 for telehealth CPT {cpt}."
            )

        # In-person E/M cannot use POS 02/10
        if cpt.startswith("992") and pos in {"02", "10"}:
            errors.append(
                f"Line {i}: UHC does not allow in-person E/M CPT {cpt} with telehealth POS {pos}."
            )





def validate_claim(data):
    errors = []
    warnings = []

    # NEW Required fields validation
    validate_required_fields(data, errors)

    # NEW IDC-10 validation
    validate_icd10(data, errors)

    # New CPT_POS Riles validation
    validate_cpt_pos_rules(data, errors)

    # New Medical Necessity validation 
    validate_medical_necessity(data, errors)

    # New Provider Rules validation
    validate_provider_rules(data, errors)

  

    for i, sl in enumerate(data.get("service_lines", []), start=1):
        if not validate_cpt_format(sl["cpt"]):
            errors.append(f"Line {i}: Invalid CPT/HCPCS code '{sl['cpt']}'.")
        if not is_valid_npi(sl["rendering_npi"]):
            errors.append(f"Line {i}: Invalid NPI '{sl['rendering_npi']}'.")
        if not sl["units"].isdigit():
            errors.append(f"Line {i}: Units must be integer.")
        if not sl["charge"].replace(".", "", 1).isdigit():
            errors.append(f"Line {i}: Charge must be numeric.")
        if not is_valid_date(sl["from_mm"], sl["from_dd"], sl["from_yy"]):
            errors.append(f"Line {i}: Invalid 'from' date.")
        if not is_valid_date(sl["to_mm"], sl["to_dd"], sl["to_yy"]):
            errors.append(f"Line {i}: Invalid 'to' date.")

    payer = detect_payer(data)
    if payer == "medicare":
        validate_medicare(data, errors)
    elif payer == "medicaid":
        validate_medicaid(data, errors)
    elif payer == "bcbs":
        validate_bcbs(data, errors)

    return {"errors": errors, "warnings": warnings}

def validate_aetna(data, errors):
    """
    Aetna-specific rules:
    - Telehealth requires modifier 95
    - POS 02 must be paired with telehealth CPTs
    - Certain CPTs require taxonomy match
    """

    telehealth_cpts = {
        "99212", "99213", "99214", "99215",
        "99421", "99422", "99423",
        "99441", "99442", "99443",
        "G2012", "G2252"
    }

    for i, sl in enumerate(data.get("service_lines", []), start=1):
        cpt = sl["cpt"]
        pos = sl["pos"]
        mod = sl.get("modifier", "")

        # Telehealth must have modifier 95
        if pos == "02" and mod != "95":
            errors.append(
                f"Line {i}: Aetna requires modifier 95 for telehealth services (POS 02)."
            )

        # Telehealth CPT required
        if pos == "02" and cpt not in telehealth_cpts:
            errors.append(
                f"Line {i}: Aetna requires telehealth-eligible CPTs for POS 02. '{cpt}' is not allowed."
            )
def run_full_pipeline(pdf_path: str):
    blocks = extract_blocks(pdf_path)
    data = extract_fields(pdf_path)
    data["service_lines"] = build_service_lines_from_blocks(blocks)
    validation = validate_claim(data)
    return data, validation


    """
    Validate that all required CMS-1500 fields are present and non-empty.
    """

    # -------------------------
    # Patient / Insured Fields
    # -------------------------
    required_patient_fields = {
        "patient_name": "Patient Name",
        "patient_street": "Patient Street Address",
        "patient_city": "Patient City",
        "patient_state": "Patient State",
        "patient_zip": "Patient ZIP Code",
        "insured_policy_number": "Policy Number",
        "insured_plan_name": "Insurance Plan Name",
    }

    for key, label in required_patient_fields.items():
        if not data.get(key):
            errors.append(f"Missing required field: {label}.")

    # -------------------------
    # Diagnosis Fields
    # -------------------------
    if not data.get("diagnosis_1"):
        errors.append("At least one diagnosis code is required (Diagnosis 1).")

    # -------------------------
    # Illness Date
    # -------------------------
    if not data.get("current_illness_mm") or not data.get("current_illness_dd") or not data.get("current_illness_yy"):
        errors.append("Missing required field: Date of Current Illness (Box 14).")

    # -------------------------
    # Provider Fields
    # -------------------------
    if not data.get("provider_rendering_id"):
        errors.append("Missing required field: Rendering Provider ID.")

    if not data.get("provider_taxonomy"):
        errors.append("Missing required field: Provider Taxonomy Code.")

    # -------------------------
    # Service Lines
    # -------------------------
    service_lines = data.get("service_lines", [])

    if not service_lines:
        errors.append("No service lines found — at least one service line is required.")
        return  # No need to check further if none exist

    for i, sl in enumerate(service_lines, start=1):
        required_sl_fields = {
            "from_mm": "From Date (MM)",
            "from_dd": "From Date (DD)",
            "from_yy": "From Date (YY)",
            "to_mm": "To Date (MM)",
            "to_dd": "To Date (DD)",
            "to_yy": "To Date (YY)",
            "pos": "Place of Service",
            "cpt": "CPT/HCPCS Code",
            "diag_ptr": "Diagnosis Pointer",
            "charge": "Charge Amount",
            "units": "Units",
            "rendering_npi": "Rendering Provider NPI",
        }

        for key, label in required_sl_fields.items():
            if not sl.get(key):
                errors.append(f"Line {i}: Missing required field: {label}.")
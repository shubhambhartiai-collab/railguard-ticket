import io
import json
import uuid
from datetime import datetime

import pandas as pd
import qrcode
import streamlit as st
from PIL import Image, ImageDraw, ImageFont

from cdp_engine import (
    analyze_cdp_sharpness,
    generate_cdp_patch,
    simulate_photocopy_attack,
)
from crypto_engine import init_keys, sign_ticket, verify_ticket_signature
from db_engine import (
    check_and_lock_ticket,
    get_audit_logs,
    init_db,
    log_audit,
    record_issued_ticket,
)

# ---------------------------------------------------------
# Page Config & Init
# ---------------------------------------------------------
st.set_page_config(
    page_title="RailGuard-Ticket | Anti-Counterfeit System",
    page_icon="🛡️",
    layout="wide",
)

init_keys()
init_db()

# Session state to hold the last generated ticket for quick testing
for key in [
    "last_ticket_img",
    "last_qr_text",
    "last_cdp_img",
    "last_payload",
]:
    if key not in st.session_state:
        st.session_state[key] = None


def build_qr_image(data_str: str, size: int = 240) -> Image.Image:
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_H,  # 30% damage recovery
        box_size=6,
        border=2,
    )
    qr.add_data(data_str)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white").convert("RGB")
    return img.resize((size, size), Image.NEAREST)


def compose_printable_ticket(payload: dict, qr_img: Image.Image, cdp_img: Image.Image) -> Image.Image:
    """Renders a thermal-printer-friendly printable ticket card."""
    w, h = 760, 390
    card = Image.new("RGB", (w, h), "white")
    draw = ImageDraw.Draw(card)

    try:
        title_font = ImageFont.truetype("arialbd.ttf", 22)
        text_font = ImageFont.truetype("arial.ttf", 17)
        small_font = ImageFont.truetype("arial.ttf", 13)
    except Exception:
        title_font = ImageFont.load_default()
        text_font = ImageFont.load_default()
        small_font = ImageFont.load_default()

    # Border & Header
    draw.rectangle([(8, 8), (w - 8, h - 8)], outline="#0B3D91", width=3)
    draw.rectangle([(8, 8), (w - 8, 56)], fill="#0B3D91")
    draw.text((22, 18), "INDIAN RAILWAYS | RAILGUARD-TICKET (PROTOTYPE)", fill="white", font=title_font)

    # Human-readable bound fields
    lines = [
        f"Ticket ID : {payload['tid']}",
        f"PNR / Ref : {payload['pnr']}",
        f"Train No. : {payload['trn']}   |   Class: {payload['cls']}",
        f"Route     : {payload['src']}  --->  {payload['dst']}",
        f"Passengers: {payload['pax']}   |   Fare: INR {payload['fare']}",
        f"Issued At : {payload['ts']}",
    ]
    y = 78
    for line in lines:
        draw.text((24, y), line, fill="#111111", font=text_font)
        y += 32

    draw.text(
        (24, 290),
        "Security: Ed25519 Signed QR (Level H) + Seeded CDP Micro-Pattern",
        fill="#0B3D91",
        font=small_font,
    )
    draw.text(
        (24, 314),
        "Photocopying or altering this slip triggers offline Red Alert at TTE/Gate.",
        fill="#B00020",
        font=small_font,
    )

    # Place QR Code
    card.paste(qr_img.resize((190, 190), Image.NEAREST), (535, 76))
    draw.text((552, 272), "ED25519 SIGNED QR", fill="#111111", font=small_font)

    # Place CDP Micro-Pattern
    cdp_small = cdp_img.resize((120, 120), Image.NEAREST)
    card.paste(cdp_small, (390, 146))
    draw.text((390, 272), "ANTI-COPY CDP", fill="#B00020", font=small_font)

    return card


# ---------------------------------------------------------
# UI Header
# ---------------------------------------------------------
st.title("🛡️ RailGuard-Ticket | Anti-Counterfeit Ticketing MVP")
st.caption(
    "Indian Railways RailTech Challenge IC0000000192 — Ed25519 Offline Cryptography + "
    "Anti-Photocopy CDP + SQLite Anti-Replay Lock"
)

tab1, tab2, tab3 = st.tabs([
    "1. Generate Ticket (Counter)",
    "2. TTE Verifier & Attack Simulator",
    "3. Fraud Analytics Dashboard",
])

# ---------------------------------------------------------
# TAB 1: Generate Ticket
# ---------------------------------------------------------
with tab1:
    st.subheader("Issue Cryptographically Signed & Photocopy-Protected Ticket")
    col1, col2 = st.columns([1, 1.3])

    with col1:
        pnr = st.text_input("PNR / UTS Ref", value="UTS84729103")
        train_no = st.text_input("Train Number", value="12429")
        c_a, c_b = st.columns(2)
        origin = c_a.text_input("Origin Code", value="LKO")
        destination = c_b.text_input("Destination Code", value="NDLS")
        c_c, c_d, c_e = st.columns(3)
        travel_class = c_c.selectbox("Class", ["GN", "SL", "3A", "2A", "1A", "MST"])
        passengers = c_d.number_input("Passengers", min_value=1, max_value=6, value=1)
        fare = c_e.number_input("Fare (₹)", min_value=10, max_value=20000, value=685)

        if st.button("🚀 Generate RailGuard Ticket", type="primary", use_container_width=True):
            tid = f"RG-{uuid.uuid4().hex[:8].upper()}"
            payload = {
                "tid": tid,
                "pnr": pnr.strip().upper(),
                "trn": train_no.strip().upper(),
                "src": origin.strip().upper(),
                "dst": destination.strip().upper(),
                "cls": travel_class,
                "pax": int(passengers),
                "fare": int(fare),
                "ts": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            }
            qr_text = sign_ticket(payload)
            qr_img = build_qr_image(qr_text, size=240)
            cdp_img = generate_cdp_patch(tid, size=180, cell_size=2)
            ticket_img = compose_printable_ticket(payload, qr_img, cdp_img)

            record_issued_ticket(payload)

            st.session_state["last_ticket_img"] = ticket_img
            st.session_state["last_qr_text"] = qr_text
            st.session_state["last_cdp_img"] = cdp_img
            st.session_state["last_payload"] = payload
            st.success(f"Ticket `{tid}` issued and signed with Ed25519 Private Key!")

    with col2:
        if st.session_state["last_ticket_img"] is not None:
            st.image(
                st.session_state["last_ticket_img"],
                caption="Printable RailGuard Ticket (Thermal / Dot-Matrix / Laser Ready)",
                use_container_width=True,
            )
            buf = io.BytesIO()
            st.session_state["last_ticket_img"].save(buf, format="PNG")
            st.download_button(
                label="⬇️ Download Printable Ticket (PNG)",
                data=buf.getvalue(),
                file_name=f"{st.session_state['last_payload']['tid']}.png",
                mime="image/png",
                use_container_width=True,
            )
            with st.expander("View Signed QR Envelope (JSON)"):
                st.code(st.session_state["last_qr_text"], language="json")
        else:
            st.info("बायीं ओर डिटेल्स भरकर **Generate RailGuard Ticket** पर क्लिक करें।")

# ---------------------------------------------------------
# TAB 2: TTE Verifier & Attack Simulator
# ---------------------------------------------------------
with tab2:
    st.subheader("100% Offline TTE Handheld Verifier Simulation")

    if st.session_state["last_payload"] is None:
        st.warning("पहले **Tab 1** में एक टिकट जनरेट करें, फिर यहाँ असली vs नकली/फोटोकॉपी टेस्ट करें।")
    else:
        station = st.text_input("TTE Checking Station Code", value="CNB")
        threshold = st.slider(
            "CDP Sharpness Threshold (Laplacian Variance)",
            min_value=1000.0, max_value=50000.0, value=15000.0, step=500.0,
            help="Higher threshold catches even slight photocopying/blur.",
        )

        st.markdown("#### Select Test Scenario:")
        b1, b2, b3 = st.columns(3)
        run_authentic = b1.button("✅ Scan Original Print", use_container_width=True)
        run_photocopy = b2.button("🖨️ Simulate Photocopy Attack", use_container_width=True)
        run_forged = b3.button("✏️ Simulate Tampered Fare", use_container_width=True)

        qr_to_test = None
        cdp_to_test = None
        scenario = None

        if run_authentic:
            qr_to_test = st.session_state["last_qr_text"]
            cdp_to_test = st.session_state["last_cdp_img"]
            scenario = "ORIGINAL_PRINT"
        elif run_photocopy:
            qr_to_test = st.session_state["last_qr_text"]
            cdp_to_test = simulate_photocopy_attack(st.session_state["last_cdp_img"])
            scenario = "PHOTOCOPY_ATTACK"
        elif run_forged:
            tampered_env = json.loads(st.session_state["last_qr_text"])
            tampered_env["p"]["fare"] = 50  # Attacker alters fare without private key
            qr_to_test = json.dumps(tampered_env, separators=(",", ":"))
            cdp_to_test = st.session_state["last_cdp_img"]
            scenario = "TAMPERED_DATA"

        if scenario is not None:
            st.divider()
            v_col1, v_col2 = st.columns([1.2, 1])

            with v_col1:
                sig_ok, payload, sig_msg = verify_ticket_signature(qr_to_test)
                cdp_ok, cdp_score, cdp_msg = analyze_cdp_sharpness(cdp_to_test, threshold=threshold)
                tid = payload["tid"] if payload else st.session_state["last_payload"]["tid"]

                if not sig_ok:
                    st.error(f"🔴 RED ALERT — FORGED / ALTERED TICKET\n\n{sig_msg}")
                    log_audit(tid, station, "FORGED_SIGNATURE", cdp_score, sig_msg)
                elif not cdp_ok:
                    st.error(
                        f"🔴 RED ALERT — PHOTOCOPY DETECTED!\n\n"
                        f"Signature is genuine, but CDP Sharpness dropped to **{cdp_score}** "
                        f"(Minimum required: {threshold})."
                    )
                    log_audit(tid, station, "PHOTOCOPY_DETECTED", cdp_score, f"Score {cdp_score} < {threshold}")
                else:
                    first_use, db_msg = check_and_lock_ticket(tid, station)
                    if not first_use:
                        st.warning(f"🟠 AMBER/RED ALERT — DUPLICATE / REPLAY BLOCKED!\n\n{db_msg}")
                        log_audit(tid, station, "REPLAY_DUPLICATE", cdp_score, db_msg)
                    else:
                        st.success(
                            f"🟢 GREEN ALERT — AUTHENTIC ORIGINAL TICKET\n\n"
                            f"- **Ed25519 Signature:** VALID\n"
                            f"- **CDP Sharpness Score:** {cdp_score} (Original Print)\n"
                            f"- **Anti-Replay Status:** {db_msg}\n"
                            f"- **Passenger Route:** {payload['src']} → {payload['dst']} | Train {payload['trn']} | Fare ₹{payload['fare']}"
                        )
                        log_audit(tid, station, "VALID", cdp_score, "Verified original and locked")

            with v_col2:
                st.image(
                    cdp_to_test.resize((220, 220), Image.NEAREST),
                    caption=f"Analyzed CDP Patch ({scenario}) | Sharpness: {cdp_score}",
                    width=220,
                )

# ---------------------------------------------------------
# TAB 3: Fraud Analytics Dashboard
# ---------------------------------------------------------
with tab3:
    st.subheader("Live Fraud Intelligence & Offline Audit Logs")
    rows = get_audit_logs()
    if not rows:
        st.info("अभी तक कोई स्कैन लॉग नहीं है। **Tab 2** में जाकर कुछ टेस्ट स्कैन करें।")
    else:
        df = pd.DataFrame(
            rows,
            columns=["ID", "Ticket ID", "Station", "Result", "CDP Score", "Details", "Timestamp"],
        )
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Total Scans", len(df))
        m2.metric("Valid Original", int((df["Result"] == "VALID").sum()))
        m3.metric("Photocopies Caught", int((df["Result"] == "PHOTOCOPY_DETECTED").sum()))
        m4.metric(
            "Forged / Replay",
            int(df["Result"].isin(["FORGED_SIGNATURE", "REPLAY_DUPLICATE"]).sum()),
        )

        st.bar_chart(df["Result"].value_counts())
        st.dataframe(df, use_container_width=True, hide_index=True)


"""Builds the printed morning-meeting PDF from the analysis results."""

from reportlab.lib.pagesizes import letter
from reportlab.lib import colors
from reportlab.lib.units import cm
from reportlab.platypus import SimpleDocTemplate, Paragraph, Table, TableStyle, PageBreak
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle

_styles = getSampleStyleSheet()
TITLE = ParagraphStyle("Title2", parent=_styles["Title"], fontSize=20, spaceAfter=4)
SUB = ParagraphStyle("Sub", parent=_styles["Normal"], fontSize=11,
                      textColor=colors.HexColor("#444444"), spaceAfter=14)
SECTION = ParagraphStyle("Section", parent=_styles["Heading2"], fontSize=14,
                          spaceBefore=18, spaceAfter=8, textColor=colors.HexColor("#1C2B39"))
FLAG = ParagraphStyle("Flag", parent=_styles["Normal"], fontSize=10.5,
                       textColor=colors.HexColor("#7A4A16"), backColor=colors.HexColor("#FBEDE3"),
                       borderPadding=6, spaceAfter=10)
NOTE = ParagraphStyle("Note", parent=_styles["Normal"], fontSize=9,
                       textColor=colors.HexColor("#666666"), spaceAfter=6)


def _table(data, col_widths=None):
    t = Table(data, colWidths=col_widths, repeatRows=1)
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1C2B39")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 9),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F7F5F0")]),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#DDD8CC")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
    ]))
    return t


def build_pdf(output_path, today_str, bed_planning, longstay_df, eci_df, groups_df):
    doc = SimpleDocTemplate(output_path, pagesize=letter,
                             topMargin=1.8 * cm, bottomMargin=1.8 * cm,
                             leftMargin=1.8 * cm, rightMargin=1.8 * cm)
    story = []

    by_type = bed_planning["by_type"]
    total_arr = sum(v["total_arrivals"] for v in by_type.values())
    shortages = [f"{rt} short by {v['shortage']}" for rt, v in by_type.items() if v["shortage"] > 0]

    story.append(Paragraph("Morning Meeting Pack", TITLE))
    story.append(Paragraph(today_str, SUB))
    summary_bits = [f"{total_arr} S3+1B4T arrivals today"]
    if shortages:
        summary_bits.append("<font color='#C98A3E'><b>" + ", ".join(shortages) + "</b></font>")
    summary_bits.append(f"{len(longstay_df)} longstay cleanings due")
    summary_bits.append(f"{len(eci_df)} early check-ins")
    summary_bits.append(f"{int(groups_df['rooms'].sum()) if len(groups_df) else 0} group rooms")
    story.append(Paragraph(" &nbsp;|&nbsp; ".join(summary_bits), SUB))

    # --- 1. Bed planning ---
    story.append(Paragraph("1. Bed-Planning \u2014 S3 &amp; 1B4T (prior assignments ignored)", SECTION))
    if shortages:
        story.append(Paragraph("<b>Overbooking flag:</b> " + "; ".join(shortages) + ".", FLAG))
    rows = [["Metric", "S3", "1B4T"]]
    labels = [
        ("total_arrivals", "Total arrivals (prior assignments ignored)"),
        ("assigned", "Assigned based on bed preference"),
        ("explicit_preference", "  \u2013 Bed preference assigned (explicit)"),
        ("solo_no_pref_king", "  \u2013 Solo travelers allocated Double/King"),
        ("no_preference_remaining", "No preference (remaining, unallocated)"),
        ("rooms_available_after", "Rooms available after allocation"),
        ("twin_available_after", "Twin available after allocation"),
        ("king_available_after", "Double/King available after allocation"),
    ]
    for key, label in labels:
        rows.append([label, str(by_type["S3"][key]), str(by_type["1B4T"][key])])
    story.append(_table(rows, col_widths=[9 * cm, 3 * cm, 3 * cm]))

    stayovers = bed_planning["stayovers"]
    if len(stayovers):
        story.append(Paragraph(f"Stayovers today: {len(stayovers)} (kept in existing room, preference not applied).", NOTE))
    else:
        story.append(Paragraph("No stayovers today.", NOTE))

    # --- 2. Longstay cleaning ---
    story.append(Paragraph("2. Longstay Complimentary Cleaning \u2014 Due Today", SECTION))
    if len(longstay_df):
        rows = [["Room", "Type", "Guest", "Arrival", "Departure", "LOS", "Day of Stay"]]
        for _, r in longstay_df.iterrows():
            rows.append([r["ROOM"], r["ROOM_CATEGORY_LABEL"], r.get("FULL_NAME", r.get("GUEST_NAME", "")),
                         r["ARRIVAL"], r["DEPARTURE"], str(r["LOS"]), str(r["DAY_OF_STAY"])])
        story.append(_table(rows, col_widths=[1.6*cm, 1.6*cm, 4.5*cm, 2.4*cm, 2.4*cm, 1.6*cm, 2.3*cm]))
    else:
        story.append(Paragraph("No longstay cleanings due today.", NOTE))

    story.append(PageBreak())

    # --- 3. Early check-in ---
    story.append(Paragraph("3. Early Check-In (10 AM / 12 PM) \u2014 Suggested Rooms", SECTION))
    if len(eci_df):
        rows = [["Guest", "Conf. No.", "Type", "Slot", "Bed Pref", "Room", "Status"]]
        for _, r in eci_df.iterrows():
            rows.append([r["guest"], str(r["confirmation_no"]), r["room_type"], r["slot"],
                         r["bed_preference"], str(r["suggested_room"]), r["status"]])
        story.append(_table(rows, col_widths=[3.6*cm, 2.3*cm, 1.3*cm, 1.5*cm, 2.3*cm, 1.4*cm, 3.1*cm]))
        dupes = eci_df[eci_df.duplicated("guest", keep=False)]
        if len(dupes):
            names = ", ".join(sorted(set(dupes["guest"])))
            story.append(Paragraph(f"Possible duplicate booking(s) \u2013 verify: {names}.", NOTE))
    else:
        story.append(Paragraph("No early check-ins today.", NOTE))

    # --- 4. Groups ---
    story.append(Paragraph("4. Group Arrivals \u2014 by Block Code", SECTION))
    if len(groups_df):
        rows = [["Block Code", "Room Type", "Bed Preference", "Rooms"]]
        for _, r in groups_df.iterrows():
            rows.append([r["BLOCK_CODE"], r["ROOM_CATEGORY_LABEL"], r["BED_PREF"], str(r["rooms"])])
        story.append(_table(rows, col_widths=[4*cm, 3*cm, 4*cm, 2.5*cm]))
        totals = groups_df.groupby("BLOCK_CODE")["rooms"].sum()
        totals_str = " | ".join(f"{b}: {n} rooms" for b, n in totals.items())
        story.append(Paragraph(f"Totals \u2014 {totals_str} | {int(totals.sum())} rooms overall.", NOTE))
    else:
        story.append(Paragraph("No group arrivals today.", NOTE))

    doc.build(story)

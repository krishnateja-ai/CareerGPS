"""
Generates a realistic-looking PDF resume matching Priya's exact profile
from the CareerGPS brief: B.Tech CS, Nagpur college, 72%, manual testing
internship, basic Python, two unlabelled GitHub projects.

This is test fixture generation, not part of the product. Used to validate
resume_parser.py end-to-end against something that looks like a real
resume layout, not a clean text dump.
"""

from reportlab.lib.pagesizes import A4
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch

styles = getSampleStyleSheet()
heading_style = ParagraphStyle("Heading", parent=styles["Heading2"], spaceAfter=4, spaceBefore=10)
body_style = ParagraphStyle("Body", parent=styles["Normal"], spaceAfter=4, leading=14)

doc = SimpleDocTemplate("/home/claude/careergps/data/priya_resume.pdf", pagesize=A4,
                         topMargin=0.6*inch, bottomMargin=0.6*inch)

content = []

content.append(Paragraph("<b>Priya Deshmukh</b>", styles["Title"]))
content.append(Paragraph("Nagpur, Maharashtra | priya.deshmukh@email.com | +91 98XXXXXX21", body_style))
content.append(Spacer(1, 12))

content.append(Paragraph("EDUCATION", heading_style))
content.append(Paragraph(
    "Bachelor of Technology, Computer Science Engineering<br/>"
    "Shree Engineering College, Nagpur (NAAC B+) — 2021 to 2025<br/>"
    "Aggregate: 72%",
    body_style
))

content.append(Paragraph("SKILLS", heading_style))
content.append(Paragraph(
    "Programming Languages: Python, C, Java (basic)<br/>"
    "Tools: Git, MySQL, Manual Testing, Selenium (basic)<br/>"
    "Other: HTML, CSS",
    body_style
))

content.append(Paragraph("EXPERIENCE", heading_style))
content.append(Paragraph(
    "Quality Assurance Intern — Jan 2025 to Mar 2025<br/>"
    "Bright Edge IT Services, Nagpur<br/>"
    "Wrote and executed manual test cases for a client web application. "
    "Logged bugs in JIRA. Assisted senior QA with regression test cycles. "
    "Did not write automation scripts.",
    body_style
))

content.append(Paragraph("PROJECTS", heading_style))
content.append(Paragraph(
    "Student Result Management System (Academic Project, 6th Semester)<br/>"
    "Python and MySQL based desktop application to store and calculate student "
    "marks. Built with a partner. No deployment.",
    body_style
))
content.append(Paragraph(
    "Simple Calculator and Quiz App (Personal Project)<br/>"
    "Console-based Python applications built while learning fundamentals.",
    body_style
))

content.append(Paragraph("CERTIFICATIONS", heading_style))
content.append(Paragraph(
    "Python for Everybody — Coursera (audit, not completed)<br/>"
    "Software Testing Fundamentals — Udemy",
    body_style
))

doc.build(content)
print("Resume PDF generated.")
